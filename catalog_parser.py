"""Public competitor catalogues. Python 3.10+, lxml."""
import argparse
import csv
import itertools
import gzip
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
from collections import Counter
from contextlib import closing, contextmanager
from article_match import ArticleIndex
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from http.cookiejar import CookieJar
from http.client import IncompleteRead, HTTPSConnection, HTTPException
from urllib.request import getproxies
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urljoin, parse_qs
from urllib.request import Request, urlopen, build_opener, HTTPCookieProcessor

from lxml import etree, html


SHOPS = {"directshop": "Directshop", "greenprice": "GreenPrice", "forcecom": "Forcecom",
         "arondite": "Arondite", "starlinecomp": "StarlineComp", "whitewind": "Белый Ветер",
         "sulpak": "Sulpak"}
HOSTS = {shop: shop + ".kz" for shop in SHOPS}
HOSTS["whitewind"] = "shop.kz"
HOSTS["sulpak"] = "www.sulpak.kz"
DELISTED = "delisted"
FIELDS = ["shop", "url", "checked_utc", "name", "category", "brand", "article", "shop_sku",
          "variant_id", "price_kzt", "availability", "pickup_note", "match",
          "over_sku", "over_url", "candidate_skus", "error"]


def clean(value):
    return " ".join(str(value or "").split())


def text(node, xpath):
    return clean(node.xpath("string((" + xpath + ")[1])"))


def klass(name):
    return 'contains(concat(" ",normalize-space(@class)," ")," ' + name + ' ")'


def price(value):
    value = re.sub(r"[\s₸]", "", str(value or "")).replace(",", ".")
    try:
        n = Decimal(value)
        if n.is_finite() and n > 0:
            return format(n, "f")
    except InvalidOperation:
        pass
    return ""


def check_host(url, host):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != host or parts.username or parts.port not in (None, 443):
        raise ValueError(f"Неожиданный адрес {url}")


class CardRemoved(ValueError):
    """The seller removed the product URL or redirects it to the catalogue."""


class CollectionInProgress(ValueError):
    """Another process is already collecting this shop."""


@contextmanager
def collection_lock(work, shop, timeout=0):
    with closing(sqlite3.connect(work / f"catalog-{shop}-lock.sqlite", timeout=timeout)) as lease:
        try:
            lease.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            if "locked" not in str(error).casefold():
                raise
            raise CollectionInProgress("Сбор этого магазина уже идёт") from None
        yield


class Client:
    def __init__(self, host, delay):
        self.host = host
        self.delay = delay
        self.last = 0
        self.open = build_opener(HTTPCookieProcessor(CookieJar())).open if host == "shop.kz" else urlopen
        self.persistent = host in {"www.sulpak.kz","greenprice.kz","forcecom.kz"} and not getproxies().get("https")
        self.connection = None

    def fetch(self, request):
        if not self.persistent:
            return self.open(request, timeout=25)
        if self.connection is None:
            self.connection = HTTPSConnection(self.host, timeout=25)
        try:
            self.connection.request("GET", request.selector, headers=dict(request.header_items()))
            response = self.connection.getresponse()
            response.url = request.full_url
            if response.status == 200:
                return response
            response.close()
            self.connection.close()
            if response.status in (301,302,303,307,308):
                return self.open(request, timeout=25)
            raise HTTPError(request.full_url,response.status,response.reason,response.headers,None)
        except (HTTPException, ConnectionError) as error:
            self.connection.close()
            raise ConnectionError("Соединение с магазином прервано") from error

    def get(self, url, headers=None, *, product=False):
        check_host(url, self.host)
        for attempt in range(3):
            time.sleep(max(0, self.delay - (time.monotonic() - self.last)))
            self.last = time.monotonic()
            try:
                request = Request(url, headers={"User-Agent": "OVER-CatalogCompare/1.0", "Accept-Encoding":"gzip", **(headers or {})})
                with self.fetch(request) as response:
                    check_host(response.url, self.host)
                    if product and self.host == "shop.kz" and urlsplit(url).path.startswith("/offer/"):
                        if urlsplit(response.url).path.rstrip("/") in {"", "/catalog"}:
                            raise CardRemoved("Карточка перенаправляет в каталог Белого Ветра")
                    payload = response.read()
                    return gzip.decompress(payload) if response.headers.get("Content-Encoding","").lower()=="gzip" else payload
            except HTTPError as exc:
                if product and exc.code in (404, 410):
                    raise CardRemoved(f"Карточка недоступна (HTTP {exc.code})") from exc
                if exc.code not in (429, 502, 503, 504) or attempt == 2:
                    raise
                retry = exc.headers.get("Retry-After", "")
                if retry and (not retry.isdigit() or int(retry) > 120):
                    raise
                time.sleep(max(int(retry or 0), 5 * 2**attempt))
            except (TimeoutError, ConnectionError, URLError, HTTPException, gzip.BadGzipFile, EOFError):
                if self.connection:
                    self.connection.close()
                if attempt == 2:
                    raise
                time.sleep(3 * 2**attempt)


def whitewind_urls(client):
    root = etree.fromstring(client.get("https://shop.kz/sitemapcity.xml"),
                            parser=etree.XMLParser(resolve_entities=False, no_network=True))
    categories = dict.fromkeys(u.strip() for u in root.xpath('//*[local-name()="loc"]/text()')
                               if re.fullmatch(r"https://shop\.kz/almaty/offers/[^/]+/", u.strip()))
    seen = set()
    for category in categories:
        page, last = 1, 1
        while page <= last:
            url = category if page == 1 else f"{category}?PAGEN_2={page}"
            try:
                doc = html.fromstring(client.get(url), parser=html.HTMLParser(encoding="utf-8"))
            except HTTPError as error:
                if error.code != 404:
                    raise
                break
            for href in doc.xpath('//*[' + klass("bx_catalog_item_title") + ']//a/@href'):
                link = urljoin(category, href)
                if re.fullmatch(r"https://shop\.kz/offer/[^/?#]+/", link) and link not in seen:
                    seen.add(link)
                    yield link + "?city=almaty"
            for href in doc.xpath('//a[contains(@href,"PAGEN_2=")]/@href'):
                target = urlsplit(urljoin(category, href))
                number = parse_qs(target.query).get("PAGEN_2", [""])[0]
                if target.path == urlsplit(category).path and number.isdecimal():
                    last = max(last, int(number))
            page += 1
    if not seen:
        raise ValueError("В каталоге Алматы нет ссылок на карточки Белого Ветра")


def sulpak_urls(client):
    base = "https://www.sulpak.kz"
    root = etree.fromstring(client.get(base + "/sitemap-almaty-ru.xml"),
                            parser=etree.XMLParser(resolve_entities=False, no_network=True))
    categories = dict.fromkeys(u.strip() for u in root.xpath('//*[local-name()="loc"]/text()')
                               if re.fullmatch(r"https://www\.sulpak\.kz/f/[^/?#]+/?", u.strip()))
    priority = ("noutbuki", "monitoriy", "zhestkie_diski_hdd_i_ssd", "operativnaya_pamyat", "processoriy",
                "materinskie_platiy", "kompyuterniye_miyshi", "klaviaturiy", "modemiy_i_routeriy", "naushniki")
    rank = {name: position for position, name in enumerate(priority)}
    seen = set()
    for category in sorted(categories, key=lambda url: rank.get(url.rstrip("/").rsplit("/", 1)[-1], len(rank))):
        page, last = 1, 1
        while page <= last:
            url = category if page == 1 else f"{category}?page={page}"
            try:
                doc = html.fromstring(client.get(url), parser=html.HTMLParser(encoding="utf-8"))
            except HTTPError as error:
                if error.code != 404:
                    raise
                break
            if not almaty_sulpak(doc):
                raise ValueError("Каталог Sulpak открыт для другого города")
            links = {urljoin(base, href) for href in doc.xpath(
                '//*[' + klass("product__item-name") + ']//a/@href')}
            for link in sorted(links - seen):
                if re.fullmatch(r"https://www\.sulpak\.kz/g/[^/?#]+/?", link):
                    seen.add(link)
                    yield link
            if page == 1 and links:
                for item in structured_products(doc):
                    offer = item.get("offers")
                    if isinstance(offer, dict) and str(offer.get("offerCount", "")).isdecimal():
                        total = int(offer["offerCount"])
                        last = max(last, (total + len(links) - 1) // len(links))
            page += 1
    if not seen:
        raise ValueError("В каталоге Sulpak нет товарных карточек Алматы")


DIRECT_PRODUCT = re.compile(r"/products/[^/?#]+/?")
STAR_PRODUCT = re.compile(r"/magazin/product/(?:magazin/product/)?[^/?#]+/?")
FORCE_PRODUCT = re.compile(r"/catalog/[^/]+/model/\d+/")


def forcecom_urls(client):
    base = "https://forcecom.kz/catalog/"
    pending = dict.fromkeys([base])
    visited, seen = set(), set()
    failed_pages = 0
    section_links = '|'.join('//a[' + klass(name) + ']/@href' for name in
                            ('sections-block__item-link', 'sections-list__item-link', 'sublink', 'top-level-link'))
    while pending:
        url = next(iter(pending))
        del pending[url]
        visited.add(url)
        page, category = url, urlsplit(url).path
        while page:
            try:
                doc = html.fromstring(client.get(page), parser=html.HTMLParser(encoding="utf-8"))
            except HTTPError as error:
                if error.code != 404:
                    raise
                break
            except (TimeoutError, ConnectionError, URLError, IncompleteRead):
                # A broken branch must not prevent indexing all remaining categories.
                if page == base or failed_pages >= 5:
                    raise
                failed_pages += 1
                break
            for href in doc.xpath('//*[' + klass("catalog-item") + ']//a[contains(@href,"/model/")]/@href'):
                link = urljoin(url, href)
                if (link not in seen and urlsplit(link).hostname == client.host
                        and FORCE_PRODUCT.fullmatch(urlsplit(link).path) and not urlsplit(link).query):
                    seen.add(link)
                    yield link
            if page == url:
                for href in doc.xpath(section_links):
                    link = urljoin(url, href)
                    target = urlsplit(link)
                    if (link not in visited and target.hostname == client.host and not target.query and not target.fragment
                            and re.fullmatch(r"/catalog/[^/]+/", target.path)):
                        pending[link] = None
                if url == base and not pending:
                    raise ValueError("Forcecom не показал разделы каталога")
            next_href = text(doc, '//a[' + klass("arrows-pagination__next") + ']/@href')
            page = urljoin(url, next_href) if next_href else ""
            if page:
                target = urlsplit(page)
                if (page in visited or target.hostname != client.host or target.path != category
                        or not re.fullmatch(r"PAGEN_1=\d+", target.query)):
                    break
                visited.add(page)
    if not seen:
        raise ValueError("В разделах Forcecom не найдены товарные карточки")
    if failed_pages:
        raise ValueError(f"Forcecom не ответил на {failed_pages} страницах каталога")


def directshop_list(client):
    base = "https://directshop.kz/"
    url = base + "all-products"
    visited = set()
    while url and url not in visited:
        visited.add(url)
        doc = html.fromstring(client.get(url), parser=html.HTMLParser(encoding="utf-8"))
        for href in doc.xpath('//a[' + klass("product_name") + ']/@href'):
            link = urlsplit(urljoin(base, href))
            if link.hostname == client.host and DIRECT_PRODUCT.fullmatch(link.path):
                yield urljoin(base, link.path.rstrip("/"))
        target = text(doc, '//link[@rel="next"]/@href')
        if len(visited) == 1 and doc.xpath('//a[@href="https://directshop.kz/all-products/page-all"]'):
            target = base + "all-products/page-all"
        url = urljoin(url, target) if target else ""
        if url and (urlsplit(url).hostname != client.host
                    or not re.fullmatch(r"/all-products/page-(?:\d+|all)", urlsplit(url).path)):
            raise ValueError("Неожиданная следующая страница каталога Directshop")


def starline_list(client, sections):
    pages = dict.fromkeys(["https://starlinecomp.kz/magazin/", *sections])
    visited = set()
    while pages:
        url = next(iter(pages))
        del pages[url]
        visited.add(url)
        try:
            doc = html.fromstring(client.get(url), parser=html.HTMLParser(encoding="utf-8"))
        except HTTPError as error:
            if error.code != 404:
                raise
            continue
        for href in doc.xpath('//a/@href'):
            link = urljoin(url, href).split("#", 1)[0]
            target = urlsplit(link)
            if target.scheme != "https" or target.hostname != client.host:
                continue
            if not target.query and STAR_PRODUCT.fullmatch(target.path):
                yield link
            elif link not in visited and ((not target.query and target.path.startswith("/magazin/folder/"))
                    or (target.path == urlsplit(url).path and re.fullmatch(r"(?:page|p|pagenumber)=\d+", target.query))):
                pages[link] = None


def product_urls(client, shop):
    if shop == "whitewind":
        yield from whitewind_urls(client)
        return
    if shop == "sulpak":
        yield from sulpak_urls(client)
        return
    if shop == "forcecom":
        yield from forcecom_urls(client)
        return
    visited, seen, starline_sections = set(), set(), []

    def walk(url):
        if url in visited:
            return
        visited.add(url)
        root = etree.fromstring(client.get(url), parser=etree.XMLParser(resolve_entities=False, no_network=True))
        kind = etree.QName(root).localname
        if kind not in ("urlset", "sitemapindex"):
            raise ValueError("Некорректная карта сайта " + url)
        for loc in root.xpath('./*/*[local-name()="loc"]'):
            link = (loc.text or "").strip()
            if shop == "greenprice" and kind == "urlset" and hasattr(client, "modified"):
                changed = loc.getparent().findtext("{*}lastmod")
                if changed:
                    try:
                        stamp = datetime.fromisoformat(changed)
                        if stamp.tzinfo:
                            client.modified[link] = stamp.timestamp()
                    except ValueError:
                        pass
            check_host(link, client.host)
            path = urlsplit(link).path
            if shop == "starlinecomp" and path.startswith("/magazin/folder/"):
                starline_sections.append(link)
            if kind == "sitemapindex":
                if (shop == "directshop"
                        or (shop == "greenprice" and re.fullmatch(r"/branched-sitemap/products(?:-\d+)?\.xml", path))):
                    yield from walk(link)
            elif link not in seen and (shop == "greenprice"
                    or (shop == "directshop" and DIRECT_PRODUCT.fullmatch(path))
                    or (shop == "arondite" and re.fullmatch(r"/product-[^/]+\.html", path))
                    or (shop == "starlinecomp" and STAR_PRODUCT.fullmatch(path))):
                if shop == "directshop":
                    link = link.rstrip("/")
                if link in seen:
                    continue
                seen.add(link)
                yield link

    try:
        yield from walk("https://" + client.host + "/sitemap.xml")
    except (OSError, IncompleteRead, ValueError, etree.LxmlError) as error:
        if shop not in ("directshop", "starlinecomp") or (
                isinstance(error, HTTPError) and error.code in (403, 429, 503)):
            raise
        # Both shops also expose a navigable catalogue independent of the XML feed.
        print(f"{shop}: карта сайта недоступна, обход каталога ({type(error).__name__})", file=sys.stderr)
    extra = (directshop_list(client) if shop == "directshop" else
             starline_list(client, starline_sections) if shop == "starlinecomp" else ())
    for link in extra:
        if link not in seen:
            seen.add(link)
            yield link
    if not seen:
        raise ValueError("Карта не содержит товарных ссылок")


def parse_direct(doc):
    cards = doc.xpath('//*[' + klass("fn_product") + '][.//h1]')
    if len(cards) != 1:
        raise ValueError("Не найдена основная карточка Directshop")
    card = cards[0]
    name = text(card, ".//h1")
    currency = text(card, './/*[@itemprop="priceCurrency"]/@content')
    if currency and currency != "KZT":
        raise ValueError("Неожиданная валюта " + currency)
    sku = text(card, './/*[@itemprop="sku"]')
    base = dict(name=name, brand=text(card, './/*[@itemprop="brand"]'),
                availability=text(card, './/*[' + klass("available") + ']'),
                pickup_note="", article=sku, shop_sku=sku)
    for block in card.xpath('.//*[' + klass("ds-benefit") + ']'):
        note = clean(block.text_content())
        if "Самовывоз" in note and "Алматы" in note:
            base["pickup_note"] = note
            break
    options = card.xpath('.//select[@name="variant"]/option')
    main_price = price(text(card, './/*[@itemprop="price"]/@content'))
    if len(options) <= 1:
        option = options[0] if options else {}
        article = clean(option.get("data-sku")) or sku
        return [dict(base, article=article, shop_sku=article, variant_id=option.get("value", ""),
                     price_kzt=main_price or price(option.get("data-price")))]
    rows = []
    for option in options:
        qty = clean(option.get("data-stock"))
        article = clean(option.get("data-sku"))
        status = ("В наличии" if int(qty) > 0 else "Нет в наличии") if qty.isdigit() else "Не подтверждено"
        rows.append(dict(base, name=clean(name + " " + option.text_content()), article=article,
                         shop_sku=article, variant_id=option.get("value", ""), availability=status,
                         price_kzt=price(option.get("data-price"))))
    return rows


def parse_green(doc):
    cards = doc.xpath('//*[@id="product-product"][.//h1]')
    if len(cards) != 1:
        raise ValueError("Не найдена основная карточка GreenPrice")
    card = cards[0]
    product = {}
    for raw in doc.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("@type") == "Product":
            product = obj
            break
    offer = product.get("offers") or {}
    if not isinstance(offer, dict):
        offer = {}
    meta = './/ul[' + klass("us-product-meta") + ']/li'
    article = text(card, meta + '[contains(text(),"Партномер")]//*[' + klass("us-copy-value") + ']')
    brand = text(card, meta + '[contains(text(),"Производитель")]/a')
    visible_price = text(card, './/*[' + klass("us-price-actual") + ']')
    if offer.get("priceCurrency") not in (None, "KZT"):
        raise ValueError("Неожиданная валюта")
    amount = price(visible_price) if "₸" in visible_price else ""
    if not amount and offer.get("priceCurrency") == "KZT":
        amount = price(offer.get("price"))
    return [dict(name=text(card, ".//h1"), brand=brand, article=article or clean(product.get("mpn")),
                 shop_sku=text(card,'.//*[' + klass("us-product-code-box") + ']//b') or clean(product.get("sku")),
                 price_kzt=amount, availability=text(card,'.//*[' + klass("us-product-stock") + ']')
                 or clean(offer.get("availability")).rsplit("/", 1)[-1], pickup_note="")]


def stock_label(value):
    key = value.rsplit("/", 1)[-1]
    return {"InStock": "В наличии", "OutOfStock": "Нет в наличии",
            "PreOrder": "Предзаказ", "BackOrder": "Под заказ"}.get(key, key)


def parse_force(doc):
    cards = doc.xpath('//*[substring-after(@itemtype,"schema.org/")="Product"]')
    if len(cards) != 1:
        raise ValueError("Не найдена основная карточка Forcecom")
    card = cards[0]
    props = {(text(el, './/*[@itemprop="name"]/@content') or text(el, './/*[@itemprop="name"]')).casefold():
             text(el, './/*[@itemprop="value"]/@content') or text(el, './/*[@itemprop="value"]')
             for el in card.xpath('.//*[@itemprop="additionalProperty"]')}
    if text(card, './/*[@itemprop="priceCurrency"]/@content') not in ("", "KZT"):
        raise ValueError("Неожиданная валюта Forcecom")
    return [dict(name=text(doc, "//h1"), brand=props.get("производитель", ""),
                 article=text(card, './/*[@itemprop="mpn"]/@content|.//*[@itemprop="mpn"]/text()')
                 or props.get("код производителя", "") or props.get("партномер", ""),
                 shop_sku=text(card, './/*[@itemprop="sku"]/@content'),
                 price_kzt=price(text(card, './/*[@itemprop="price"]/@content')),
                 availability=stock_label(text(card, './/*[@itemprop="availability"]/@href')),
                 pickup_note="")]


def parse_arondite(doc):
    product = None
    for raw in doc.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("@type") == "Product":
            product = obj
            break
    if not product:
        # Some pages only publish the offer in the main HTML block.
        main = doc.xpath('//main//*[' + klass("pd-info") + '][./h1]')
        if len(main) == 1:
            card = main[0]
            article = text(card, './/*[' + klass("pd-pn") + ']//b')
            amount = text(card, './/*[' + klass("pd-price") + ']')
            if article and amount.casefold() == "цена по запросу":
                raise CardRemoved("Цена по запросу")
            status = text(card, './/*[' + klass("product-stock") + ']')
            if re.match(r"^(под заказ|предзаказ|нет в наличии)",status,re.I):
                raise CardRemoved("Нет в наличии")
            if re.search(r"заказ от (?:[2-9]|[1-9]\d+) шт",status,re.I):
                raise CardRemoved("Минимальный заказ больше одной штуки")
            if (article and status.casefold() == "в наличии"
                    and re.fullmatch(r"[\d\s]+₸",amount) and price(amount)):
                return [dict(name=text(card,"./h1"),article=article,shop_sku="",
                             brand=text(card,'.//*['+klass("product-brand")+']//img/@alt'),
                             price_kzt=price(amount),availability="В наличии",
                             pickup_note=text(card,'.//*[not(*) and starts-with(normalize-space(.),"Склад:")]'))]
    if not product or not text(doc, "//h1"):
        raise ValueError("Не найдена карточка Arondite")
    offer = product.get("offers") or {}
    if offer.get("priceCurrency") != "KZT":
        raise ValueError("Не подтверждена валюта Arondite")
    brand = product.get("brand") or ""
    return [dict(name=text(doc, "//h1"), brand=brand.get("name", "") if isinstance(brand, dict) else brand,
                 article=clean(product.get("mpn")), shop_sku=clean(product.get("sku")),
                 price_kzt=price(offer.get("price")), availability=stock_label(clean(offer.get("availability"))),
                 pickup_note=text(doc, '//*[not(*) and starts-with(normalize-space(.),"Склад:")]'))]


def parse_starline(doc):
    cards = doc.xpath('//form[' + klass("shop2-product") + ']')
    if len(cards) != 1:
        raise ValueError("Не найдена основная карточка StarlineComp")
    card = cards[0]
    name = text(doc, "//h1")
    # The shop's numeric «Артикул» is its internal ID. The printed manufacturer
    # part number is often in parentheses in the product heading.
    parts = [v for v in re.findall(r"\(([A-Za-z0-9][A-Za-z0-9./_#+-]{4,})\)", name)
             if re.search(r"\d", v) and re.search(r"[-./_]|[A-Za-z].*\d.*[A-Za-z]", v)]
    specs = {text(el, './/*[' + klass("option-title") + ']').casefold().rstrip(":"):
             text(el, './/*[' + klass("option-body") + ']')
             for el in doc.xpath('//*[' + klass("option-item__inner") + ']')}
    article = next((specs[key] for key in ("код производителя", "артикул производителя", "партномер", "part number")
                    if specs.get(key)), "")
    brand = text(card, './/*[' + klass("gr-vendor-block") + ']/a') or specs.get("производитель", "")
    cats = [clean(a.text_content()) for a in doc.xpath('//*[' + klass("site-path") + ']//a')
            if clean(a.text_content()).casefold() not in ("главная", brand.casefold())]
    block = './/*[' + klass("product-price") + ']//*[' + klass("price-current") + ']'
    amount = price(text(card, block + '/strong')) if text(card, block + '/span').casefold() in ("тенге", "₸") else ""
    return [dict(name=name, category=cats[-1] if cats else "", brand=brand,
                 article=article or (parts[0] if len(parts) == 1 else ""),
                 shop_sku=text(card, './/*[' + klass("shop2-product-article") + ']/text()[normalize-space()]'),
                 price_kzt=amount, availability=text(card, './/*[' + klass("gr-amount-flag") + ']'),
                 pickup_note="")]


def parse_whitewind(doc):
    sku = text(doc, '//*[' + klass("article-value") + ']')
    if not sku or not text(doc, "//h1"):
        raise ValueError("Не найдена карточка Белого Ветра")
    props = {}
    for item in doc.xpath('//*[' + klass("dotted-item") + ']'):
        label = text(item, './*[' + klass("dotted-item__title") + ']').rstrip(":")
        value = text(item, './*[' + klass("dotted-item__value") + ']')
        if value:
            props[label] = value
    addresses = [clean(e.text_content()) for e in doc.xpath('//*[' + klass("bxe-store-list") + ']/div/div[1]')]
    local = list(dict.fromkeys(a for a in addresses if re.match(r"г\.\s*Алматы\s*,", a, re.I)))
    amount = props.get("Цена в интернет-магазине", "")
    return [dict(name=text(doc, "//h1"), article=props.get("Код производителя") or props.get("Партномер")
                 or props.get("UID товара", ""), brand=props.get("Производитель", ""), shop_sku=sku,
                 price_kzt=price(amount) if "₸" in amount else "",
                 availability="В наличии в Алматы" if local else "Наличие в Алматы не подтверждено",
                 pickup_note=" / ".join(local))]


def structured_products(doc):
    for raw in doc.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            item = json.loads(raw)
        except ValueError:
            continue
        if isinstance(item, dict) and item.get("@type") == "Product":
            yield item


def almaty_sulpak(doc):
    return (bool(re.search(r"\bв Алматы\b", text(doc, "//title"), re.I))
            or text(doc, '//*[' + klass("link__dashed") + '][normalize-space(.)="Алматы"]') == "Алматы")


def parse_sulpak(doc):
    if not almaty_sulpak(doc):
        raise ValueError("Карточка Sulpak должна быть для Алматы")
    stock = text(doc, '//*[' + klass("product__main-in-stock") + ']').casefold()
    unavailable = stock.startswith(("нет в наличии", "нет нового товара", "товар закончился"))
    products = list(structured_products(doc))
    if len(products) > 1 or (not products and not unavailable):
        raise ValueError("Товар Sulpak не найден")
    product = products[0] if products else {}
    offer = product.get("offers")
    offer = offer if isinstance(offer, dict) else {}
    if offer.get("priceCurrency") not in (None, "KZT"):
        raise ValueError("Валюта на карточке Sulpak отличается от тенге")
    labels = doc.xpath('//*[' + klass("title__block-info") + ']/text()')
    codes = set(re.findall(r"\bКод товара:\s*(\d+)\b", clean(" ".join(labels))))
    if len(codes) != 1:
        raise ValueError("Код карточки Sulpak не подтверждён")
    amount = price(offer.get("price")) if not unavailable and offer.get("priceCurrency") == "KZT" else ""
    availability = "OutOfStock" if unavailable else clean(offer.get("availability")).rsplit("/", 1)[-1]
    shown = {price(node.text_content()) for node in doc.xpath('//*[' + klass("product__price") + ']')
             if "₸" in node.text_content()}
    if availability == "InStock" and (not amount or amount not in shown):
        if any(re.match(r"^от\s+\d",clean(n.text_content()),re.I)
               for n in doc.xpath('//*[' + klass("product__price") + ']')):
            raise CardRemoved("Только нижняя граница цены")
        raise ValueError("Цена в наличии на карточке Sulpak не подтверждена")
    if availability == "InStock" and not stock.startswith(("есть в наличии в алматы", "в наличии в алматы")):
        availability = "Наличие в Алматы не подтверждено"
    maker = product.get("brand")
    return [dict(name=text(doc, "//h1"), shop_sku=codes.pop(), price_kzt=amount if amount in shown else "",
                 brand=clean(maker.get("name") if isinstance(maker, dict) else maker),
                 article=clean(product.get("mpn")), availability=availability, pickup_note="")]


PARSERS = {"whitewind": parse_whitewind, "directshop": parse_direct, "greenprice": parse_green, "forcecom": parse_force,
           "arondite": parse_arondite, "starlinecomp": parse_starline, "sulpak": parse_sulpak}


def read_card(client, shop, url):
    doc = html.fromstring(client.get(url, product=True), parser=html.HTMLParser(encoding="utf-8"))
    rows = PARSERS[shop](doc)
    crumbs = [clean(a.text_content()) for a in doc.xpath('//*[contains(@class,"breadcrumb")]//a[@href]')]
    category = next((v for v in reversed(crumbs) if v and v != "Главная"), "")
    for row in rows:
        if not row["name"]:
            raise ValueError("Пустое название товара")
        row.setdefault("category", category)
    return rows


def index_over(path):
    return ArticleIndex(json.loads(path.read_text(encoding="utf-8-sig")))


def compare(row, index):
    if index is None:
        return {"match": "Не сопоставлялось"}
    return index.compare(row)


def export(path, db, index):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8-sig", newline="", dir=path.parent,
                                     suffix=".tmp", delete=False) as f:
        tmp = Path(f.name)
        try:
            out = csv.DictWriter(f, FIELDS, delimiter=";")
            out.writeheader()
            for shop, url, stamp, payload, error in db.execute(
                "SELECT shop,url,stamp,payload,error FROM targets JOIN cards USING(shop,url) ORDER BY shop,url"
            ):
                for row in json.loads(payload) or [{}]:
                    row.update(shop=shop, url=url, checked_utc=stamp, error=error)
                    if not error:
                        row.update(compare(row, index))
                    out.writerow({k: ("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v)
                                  for k,v in row.items()})
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def collect_shop(shop, args, db):
    client = Client(HOSTS[shop], args.delay)
    stats = Counter()
    failed = False
    try:
        urls = product_urls(client, shop)
        for url in itertools.islice(urls, args.limit):
            db.execute("INSERT INTO targets VALUES(?,?)", (shop, url))
            if args.resume and db.execute("SELECT 1 FROM cards WHERE shop=? AND url=? AND error=''",
                                         (shop, url)).fetchone():
                stats["cached"] += 1
                continue
            stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
            try:
                rows = read_card(client, shop, url)
                error = ""
                stats["ok"] += 1
            except CardRemoved:
                rows, error = [], DELISTED
                stats["removed"] += 1
            except (ValueError, OSError, etree.LxmlError) as exc:
                rows, error = [], str(exc)
                stats["errors"] += 1
                failed = True
            if error in {"", DELISTED} or not db.execute(
                    "SELECT 1 FROM cards WHERE shop=? AND url=? AND error IN ('', ?)",
                    (shop, url, DELISTED)).fetchone():
                with db:
                    db.execute("INSERT OR REPLACE INTO cards VALUES(?,?,?,?,?)",
                               (shop, url, stamp, json.dumps(rows, ensure_ascii=False), error))
            if sum(stats.values()) % 100 == 0:
                print(shop, dict(stats), flush=True)
            if error.startswith(("HTTP Error 403", "HTTP Error 429", "HTTP Error 503")):
                print(shop, error, file=sys.stderr)
                break
    except (ValueError, OSError, etree.LxmlError) as exc:
        print(f"{shop}: ошибка карты сайта: {exc}", file=sys.stderr)
        failed = True
    print(shop, dict(stats), flush=True)
    return failed


def run(args):
    index = index_over(args.over) if args.over else None
    if args.cache.resolve() == args.output.resolve() or (args.over and args.over.resolve() in
            (args.cache.resolve(), args.output.resolve())):
        raise ValueError("Входной файл, CSV и кэш должны иметь разные пути")
    args.cache.parent.mkdir(parents=True, exist_ok=True)
    # Other shops can write to the same cache while this worker fetches a page.
    db = sqlite3.connect(args.cache, timeout=30, isolation_level=None)
    db.execute("CREATE TABLE IF NOT EXISTS cards(shop,url,stamp,payload,error,PRIMARY KEY(shop,url))")
    db.execute("CREATE TEMP TABLE targets(shop,url,PRIMARY KEY(shop,url))")
    failed = False
    try:
        shops = list(HOSTS) if args.shop == "all" else (["directshop", "greenprice"] if args.shop == "both" else [args.shop])
        for shop in shops:
            try:
                with collection_lock(args.cache.parent, shop):
                    failed |= collect_shop(shop, args, db)
            except CollectionInProgress as error:
                print(f"{shop}: {error}", file=sys.stderr)
                failed = True
        export(args.output, db, index)
    finally:
        db.close()
    return int(failed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Каталоги конкурентов → CSV для сверки с OVER")
    cli.add_argument("--shop", choices=["all", "both", *HOSTS], default="all")
    cli.add_argument("--over", type=Path, help="JSON P1 по SKU OVER с полями article, brand, url")
    cli.add_argument("--output", type=Path, default=Path("catalog_prices.csv"))
    cli.add_argument("--cache", type=Path, default=Path("catalog_cache.sqlite"))
    cli.add_argument("--resume", action="store_true", help="Использовать успешные карточки предыдущего запуска с их исходной датой")
    cli.add_argument("--limit", type=int, help="Максимум карточек на магазин; по умолчанию весь каталог")
    cli.add_argument("--delay", type=float, default=1.5, help="Интервал запросов к магазину в секундах")
    args = cli.parse_args()
    if args.delay < 0.5 or (args.limit is not None and args.limit < 1):
        cli.error("Нужны --delay от 0.5 секунды и положительный --limit")
    sys.exit(run(args))
