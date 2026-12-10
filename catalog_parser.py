"""Public competitor catalogues. Python 3.10+, lxml."""
import argparse
import csv
import itertools
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
from collections import Counter
from article_match import ArticleIndex
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urljoin, parse_qs
from urllib.request import Request, urlopen, build_opener, HTTPCookieProcessor

from lxml import etree, html


SHOPS = {"directshop": "Directshop", "greenprice": "GreenPrice", "forcecom": "Forcecom",
         "arondite": "Arondite", "starlinecomp": "StarlineComp", "whitewind": "Белый Ветер"}
HOSTS = {shop: shop + ".kz" for shop in SHOPS}
HOSTS["whitewind"] = "shop.kz"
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


class Client:
    def __init__(self, host, delay):
        self.host = host
        self.delay = delay
        self.last = 0
        self.open = build_opener(HTTPCookieProcessor(CookieJar())).open if host == "shop.kz" else urlopen

    def get(self, url, headers=None):
        check_host(url, self.host)
        for attempt in range(3):
            time.sleep(max(0, self.delay - (time.monotonic() - self.last)))
            self.last = time.monotonic()
            try:
                request = Request(url, headers={"User-Agent": "OVER-CatalogCompare/1.0", **(headers or {})})
                with self.open(request, timeout=25) as response:
                    check_host(response.url, self.host)
                    return response.read()
            except HTTPError as exc:
                if exc.code not in (429, 502, 503, 504) or attempt == 2:
                    raise
                retry = exc.headers.get("Retry-After", "")
                if retry and (not retry.isdigit() or int(retry) > 120):
                    raise
                time.sleep(max(int(retry or 0), 5 * 2**attempt))
            except (TimeoutError, URLError):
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
            doc = html.fromstring(client.get(url), parser=html.HTMLParser(encoding="utf-8"))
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


def product_urls(client, shop):
    if shop == "whitewind":
        yield from whitewind_urls(client)
        return
    visited, seen = set(), set()

    def walk(url):
        if url in visited:
            return
        visited.add(url)
        root = etree.fromstring(client.get(url), parser=etree.XMLParser(resolve_entities=False, no_network=True))
        kind = etree.QName(root).localname
        if kind not in ("urlset", "sitemapindex"):
            raise ValueError("Некорректная карта сайта " + url)
        for loc in root.xpath('./*/*[local-name()="loc"]/text()'):
            link = loc.strip()
            check_host(link, client.host)
            path = urlsplit(link).path
            if kind == "sitemapindex":
                if (shop == "directshop" or (shop == "forcecom" and path == "/sitemap-iblock-13.xml")
                        or (shop == "greenprice" and re.fullmatch(r"/branched-sitemap/products(?:-\d+)?\.xml", path))):
                    yield from walk(link)
            elif link not in seen and (shop == "greenprice"
                    or (shop == "directshop" and path.startswith("/products/"))
                    or (shop == "forcecom" and re.fullmatch(r"/catalog/[^/]+/model/\d+/", path))
                    or (shop == "arondite" and re.fullmatch(r"/product-[^/]+\.html", path))
                    or (shop == "starlinecomp" and re.fullmatch(r"/magazin/product/(?:magazin/product/)?[^/]+/?", path))):
                seen.add(link)
                yield link

    yield from walk("https://" + client.host + "/sitemap.xml")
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
    props = {text(el, './/*[@itemprop="name"]'): text(el, './/*[@itemprop="value"]')
             for el in card.xpath('.//*[@itemprop="additionalProperty"]')}
    if text(card, './/*[@itemprop="priceCurrency"]/@content') not in ("", "KZT"):
        raise ValueError("Неожиданная валюта Forcecom")
    return [dict(name=text(doc, "//h1"), brand=props.get("Производитель", ""),
                 article=props.get("Код производителя", "") or props.get("Партномер", ""),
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
    brand = text(card, './/*[' + klass("gr-vendor-block") + ']/a')
    cats = [clean(a.text_content()) for a in doc.xpath('//*[' + klass("site-path") + ']//a')
            if clean(a.text_content()).casefold() not in ("главная", brand.casefold())]
    block = './/*[' + klass("product-price") + ']//*[' + klass("price-current") + ']'
    amount = price(text(card, block + '/strong')) if text(card, block + '/span').casefold() in ("тенге", "₸") else ""
    return [dict(name=name, category=cats[-1] if cats else "", brand=brand,
                 article=parts[0] if len(parts) == 1 else "",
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


PARSERS = {"whitewind": parse_whitewind, "directshop": parse_direct, "greenprice": parse_green, "forcecom": parse_force,
           "arondite": parse_arondite, "starlinecomp": parse_starline}


def read_card(client, shop, url):
    doc = html.fromstring(client.get(url), parser=html.HTMLParser(encoding="utf-8"))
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
            client = Client(HOSTS[shop], args.delay)
            stats = Counter()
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
                    except (ValueError, OSError, etree.LxmlError) as exc:
                        rows, error = [], str(exc)
                        stats["errors"] += 1
                        failed = True
                    with db:
                        db.execute("INSERT OR REPLACE INTO cards VALUES(?,?,?,?,?)",
                                   (shop,url,stamp,json.dumps(rows,ensure_ascii=False),error))
                    if sum(stats.values()) % 100 == 0:
                        print(shop, dict(stats), flush=True)
                    if error.startswith(("HTTP Error 403", "HTTP Error 429", "HTTP Error 503")):
                        print(shop, error, file=sys.stderr)
                        break
            except (ValueError, OSError, etree.LxmlError) as exc:
                print(f"{shop}: ошибка карты сайта: {exc}", file=sys.stderr)
                failed = True
            print(shop, dict(stats), flush=True)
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
