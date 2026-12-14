"""Local store availability from the public Белый Ветер storefronts."""

import argparse
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

from lxml import etree, html

from catalog_parser import Client, clean, klass, text


HOST = "shop.kz"
BASE = "https://" + HOST
CITIES = {
    "almaty": ("Алматы", "в Алматы"),
    "astana": ("Астана", "в Астане"),
    "pavlodar": ("Павлодар", "в Павлодаре"),
}
STOCK_FIELDS = tuple(f"stock_{city}" for city in CITIES)
AVAILABLE = "В наличии"
UNLISTED = "Нет отметки о наличии"
UNCHECKED = "Не проверено"
PRODUCT = re.compile(r"/offer/[^/?#]+/")
PRIORITY = ("noutbuki", "monobloki", "smartfony", "protsessory", "ssd-diski", "myshi", "klaviatury")


def stock_time():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def open_stock(cache):
    db = sqlite3.connect(cache, timeout=25)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS whitewind_stock (
            path TEXT, city TEXT, available INTEGER NOT NULL, checked TEXT NOT NULL,
            PRIMARY KEY(path,city)
        );
        CREATE TABLE IF NOT EXISTS whitewind_stock_scan (
            city TEXT PRIMARY KEY, started TEXT NOT NULL, finished TEXT NOT NULL
        );
    """)
    return db


def read_stock(cache, path=None):
    if not cache.is_file():
        return {}, {}
    with closing(sqlite3.connect(cache.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='whitewind_stock'").fetchone():
            return {}, {}
        clause, args = (" WHERE path=?", (path,)) if path is not None else ("", ())
        cutoff = (datetime.now(timezone.utc)-timedelta(hours=48)).isoformat()
        rows = {(product, city): (available, checked) for product, city, available, checked in
                db.execute("SELECT path,city,available,checked FROM whitewind_stock" + clause, args)
                if checked >= cutoff}
        scans = dict(db.execute("SELECT city,started FROM whitewind_stock_scan"))
        return rows, scans


def stock_columns(row, snapshot):
    rows, scans = snapshot
    path = urlsplit(row.get("url", "")).path
    result = {}
    for city in CITIES:
        stock = rows.get((path, city))
        field = f"stock_{city}"
        if stock and stock[1] >= scans.get(city, ""):
            result[field] = AVAILABLE if stock[0] else UNLISTED
        elif city in scans:
            result[field] = UNLISTED
        elif row.get(field) in (AVAILABLE, UNLISTED):
            result[field] = row[field]
        elif city == "almaty" and row.get("availability") == "В наличии в Алматы" and (
                row.get("checked_utc") or stock_time()) >= (datetime.now(timezone.utc)-timedelta(hours=48)).isoformat():
            result[field] = AVAILABLE
        else:
            result[field] = UNCHECKED
    return result


def write_stock(db, records):
    db.executemany("""
        INSERT INTO whitewind_stock VALUES(?,?,?,?)
        ON CONFLICT(path,city) DO UPDATE SET available=excluded.available, checked=excluded.checked
        WHERE excluded.checked >= whitewind_stock.checked
    """, records)


def parse_doc(client, url):
    return html.fromstring(client.get(url), parser=html.HTMLParser(encoding="utf-8"))


def city_listing(client, city, url, filtered):
    doc = parse_doc(client, url)
    label = text(doc, '//input[@name="instock"]/../..')
    marker = CITIES[city][1].casefold()
    if marker not in text(doc, "//h1").casefold() and marker not in label.casefold():
        raise ValueError(f"Витрина города не подтверждена: {url}")
    if filtered and not (marker in label.casefold() and doc.xpath('//input[@name="instock" and @checked]')):
        raise ValueError(f"Фильтр наличия не активен: {url}")
    return doc


def activate_city(client, city, filtered=False):
    home = f"{BASE}/{city}/offers/noutbuki/"
    city_listing(client, city, home, filtered=False)
    if filtered:
        client.get(home + "?ajax=y&instock=on", {"X-Requested-With": "XMLHttpRequest"})


def check_card(client, city, path, shop_sku):
    activate_city(client, city)
    doc = parse_doc(client, f"{BASE}{path}?city={city}")
    if text(doc, '//*[' + klass("article-value") + ']') != shop_sku or not text(doc, "//h1"):
        raise ValueError("Код карточки Белого Ветра изменился")
    block = doc.xpath('//*[' + klass("bxe-store-list") + ']')
    if not block:
        raise ValueError("Нет блока наличия в магазинах")
    addresses = [clean(e.text_content()) for e in block[0].xpath("./div/div[1]")]
    local = re.compile(r"^г\.\s*" + re.escape(CITIES[city][0]) + r"\s*,", re.I)
    if any(local.search(address) for address in addresses):
        return 1
    if any(re.match(r"^г\.\s*", address, re.I) for address in addresses):
        raise ValueError("Карточка открылась с магазинами другого города")
    return 0


class StockChecks:
    def __init__(self, cache):
        self.cache = cache
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.pending = {}

    def check(self, path, sku, cities):
        with closing(open_stock(self.cache)) as db:
            for city in cities:
                try:
                    available = check_card(Client(HOST, 0.9), city, path, sku)
                except (ValueError, OSError, etree.LxmlError):
                    continue
                with db:
                    write_stock(db, [(path, city, available, stock_time())])

    def poll(self, row, start=False):
        path = urlsplit(row["url"]).path
        stock = stock_columns(row, read_stock(self.cache, path))
        if not PRODUCT.fullmatch(path) or not row.get("shop_sku"):
            return stock, False
        # Resolve the selected request once, even if some cities are unavailable.
        request = self.pending.get(path)
        if request is not None:
            if not request.done():
                return stock, True
            del self.pending[path]
            request.result()
            return stock_columns(row, read_stock(self.cache, path)), False
        if start:
            for old in list(self.pending):
                if self.pending[old].done():
                    del self.pending[old]
            unchecked = [city for city in CITIES if stock[f"stock_{city}"] == UNCHECKED]
            if unchecked:
                self.pending[path] = self.executor.submit(self.check, path, row["shop_sku"], unchecked)
                return stock, True
        return stock, False


def listing_stock(doc, section_url):
    products = set()
    max_page = 1
    for value in doc.xpath('//*[' + klass("bx_catalog_item_title") + ']//a/@href'):
        target = urlsplit(urljoin(section_url, value))
        if target.hostname == HOST and PRODUCT.fullmatch(target.path):
            products.add(target.path)
    for value in doc.xpath('//a[contains(@href,"PAGEN_2=")]/@href'):
        target = urlsplit(urljoin(section_url, value))
        number = parse_qs(target.query).get("PAGEN_2", [""])[0]
        if target.hostname == HOST and target.path == urlsplit(section_url).path and number.isdecimal():
            max_page = max(max_page, int(number))
    return products, max_page


def scan_city(cache, city, paths, complete, delay):
    client = Client(HOST, delay)
    activate_city(client, city, filtered=True)
    started, seen, failures = stock_time(), set(), 0
    with closing(open_stock(cache)) as db:
        for section in paths:
            url = BASE + section
            page, last = 1, 1
            while page <= last:
                paged_url = url if page == 1 else f"{url}?PAGEN_2={page}"
                try:
                    doc = city_listing(client, city, paged_url, filtered=True)
                except (ValueError, OSError, etree.LxmlError) as exc:
                    failures += 1
                    print(city, paged_url, str(exc), flush=True)
                    if getattr(exc, "code", None) in (403, 429, 503):
                        return
                    break
                products, max_page = listing_stock(doc, url)
                added = products - seen
                stamp = stock_time()
                with db:
                    write_stock(db, [(product, city, 1, stamp) for product in added])
                seen.update(added)
                last = max(last, max_page)
                page += 1
            print(city, section, len(seen), flush=True)
        if complete and not failures and seen:
            with db:
                db.execute("""
                    INSERT INTO whitewind_stock_scan VALUES(?,?,?)
                    ON CONFLICT(city) DO UPDATE SET started=excluded.started, finished=excluded.finished
                    WHERE excluded.finished >= whitewind_stock_scan.finished
                """, (city, started, stock_time()))
    print(city, "в наличии", len(seen), "ошибок", failures, flush=True)


def main():
    cli = argparse.ArgumentParser(description="Наличие Белого Ветра по городу")
    cli.add_argument("--cache", required=True, type=Path)
    cli.add_argument("--category", action="append")
    cli.add_argument("--delay", type=float, default=1.3)
    args = cli.parse_args()
    if args.delay < .8:
        cli.error("Минимальный интервал между запросами в одной сессии — 0,8 с")
    refresh_cities(args.cache, args.delay, args.category)


def refresh_cities(cache, delay=1.5, category=None):
    root = etree.fromstring(Client(HOST, delay).get(BASE + "/sitemapcity.xml"),
                            parser=etree.XMLParser(resolve_entities=False, no_network=True))
    sitemap = {urlsplit(url).path for url in root.xpath('//*[local-name()="loc"]/text()')
               if urlsplit(url).hostname == HOST}
    wanted = tuple(category or ())
    jobs = {}
    for city in CITIES:
        categories = [path for path in sitemap if re.fullmatch(rf"/{city}/offers/[^/]+/", path)]
        if wanted:
            categories = [path for path in categories if path.strip("/").rsplit("/", 1)[-1] in wanted]
        first = [f"/{city}/offers/{key}/" for key in PRIORITY if f"/{city}/offers/{key}/" in categories]
        jobs[city] = first + sorted(set(categories) - set(first))
        if not categories:
            raise ValueError(f"В карте сайта нет указанных категорий: {city}")
    with ThreadPoolExecutor(len(CITIES)) as pool:
        tasks = [pool.submit(scan_city, cache, city, jobs[city], not wanted, delay)
                 for city in CITIES]
        for task in tasks:
            task.result()


if __name__ == "__main__":
    main()
