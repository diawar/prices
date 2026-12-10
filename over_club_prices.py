"""Public OVER club prices, verified against the storefront city and product."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from lxml import etree, html

from catalog_parser import check_host, clean, klass, price
from whitewind_stock import CITIES


HOST = "over-shop.kz"
REGIONS = {"almaty": (20922, 17), "astana": (20923, 88), "pavlodar": (20924, 65)}
CITY_KEYS = {labels[0]: city for city, labels in CITIES.items()}
LOCAL_TIME = timezone(timedelta(hours=5))


def product_path(url):
    try:
        check_host(url, HOST)
    except (TypeError, ValueError):
        return ""
    path = urlsplit(url).path.rstrip("/")
    return path if re.fullmatch(r"/catalog/(?:[^/]+/)+\d+", path) else ""


def today():
    return datetime.now(LOCAL_TIME).date().isoformat()


def storefront_price(url, city, *, storefront_default=False, user_agent="Mozilla/5.0"):
    path = product_path(url)
    if not path:
        return None
    region, location = REGIONS[city]
    headers = {} if storefront_default else {"Cookie": f"current_region={region}; current_location={location}"}
    if user_agent and not storefront_default:
        headers["User-Agent"] = user_agent
    request = Request("https://" + HOST + path + "/", headers=headers)
    with urlopen(request, timeout=15) as response:
        if product_path(response.geturl()) != path:
            return None
        doc = html.fromstring(response.read(), parser=html.HTMLParser(encoding="utf-8"))
    if {clean(x) for x in doc.xpath(f'//*[{klass("js_city_chooser")}]/span[1]/text()') if clean(x)} != {CITIES[city][0]}:
        return None
    product_id = path.rsplit("/", 1)[-1]
    ids = doc.xpath(f'//*[{klass("product-info")}]/@id')
    if not any(value.rsplit("_", 1)[-1] == product_id for value in ids):
        return None
    main = doc.xpath(f'//*[{klass("product-main")}]')
    if not main:
        return None
    amounts = {
        amount for block in main for raw in block.xpath(
            f'.//*[{klass("price_group")}][./*[normalize-space(.)="Клубная цена"]]'
            '//*[@data-currency="KZT"]/@data-value'
        ) if (amount := price(raw))
    }
    if len(amounts) > 1:
        return None
    unavailable = any(block.xpath('.//*[not(*) and normalize-space(.)="Нет в наличии"]') for block in main)
    if not amounts and not unavailable:
        return None
    return (next(iter(amounts), ""), today(), unavailable)


def historical_prices(work, catalog):
    records = {}

    def load(name, default):
        source = work / name
        return json.loads(source.read_text(encoding="utf-8-sig")) if source.is_file() else default

    def add(sku, city, url, value, checked, unavailable=False):
        path = product_path(url)
        amount = price(value)
        item = catalog.get(sku)
        if city in CITIES and item and path and path == product_path(item.get("url")) and amount:
            key = (sku, city, path)
            prior = records.get(key)
            if not prior or prior[1] <= checked:
                records[key] = (amount, checked, unavailable)

    for name, checked in (
        ("over-city-listings.jsonl", "2026-12-08"),
        ("over-city-audit.jsonl", "2026-12-08"),
        ("dec9-confirmed-club.jsonl", "2026-12-09"),
        ("expanded-almaty-regional.jsonl", ""),
    ):
        source = work / name
        if not source.is_file():
            continue
        for line in source.read_text(encoding="utf-8-sig").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            stamp = row.get("checked_utc")
            day = datetime.fromisoformat(stamp).astimezone(LOCAL_TIME).date().isoformat() if stamp else checked
            if day:
                add(str(row.get("sku")), CITY_KEYS.get(row.get("city")), row.get("url"), row.get("price"),
                    day, row.get("availability") == "Нет в наличии")

    for item in load("common_city_updated.json", []):
        if len(item["city"]) == len(CITIES):
            for city, row in zip(CITIES, item["city"]):
                add(str(item["sku"]), city, item.get("url"), row.get("club"), "2026-12-09")
    for page in load("almaty-pc-over.json", []):
        for row in page["rows"]:
            add(str(row.get("sku")), "almaty", row.get("over"), row.get("club"), "2026-12-10")
    return records


class ClubPrices:
    def __init__(self, db, work, catalog):
        self.db = db
        self.history = historical_prices(work, catalog)
        self.pool = ThreadPoolExecutor(max_workers=3)
        self.jobs = {}
        self.failed_until = {}
        self.pause_until = 0
        db.execute("""CREATE TABLE IF NOT EXISTS over_club_prices (
            sku TEXT, city TEXT, path TEXT, price TEXT NOT NULL, checked TEXT NOT NULL,
            unavailable INTEGER NOT NULL, PRIMARY KEY (sku, city, path)
        )""")

    def collect(self):
        for key, future in list(self.jobs.items()):
            if not future.done():
                continue
            del self.jobs[key]
            try:
                observation = future.result()
            except HTTPError as exc:
                if exc.code in (429, 503):
                    self.pause_until = monotonic() + 90
                observation = None
            except (OSError, ValueError, etree.LxmlError):
                observation = None
            if observation is None:
                self.failed_until[key] = monotonic() + 300
                continue
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO over_club_prices VALUES (?, ?, ?, ?, ?, ?)",
                                (*key, *observation))

    def lookup(self, sku, city, url):
        key = (sku, city, product_path(url))
        saved = self.db.execute(
            "SELECT price, checked, unavailable FROM over_club_prices WHERE sku = ? AND city = ? AND path = ?", key
        ).fetchone()
        previous = self.history.get(key)
        return previous if previous and (not saved or previous[1] > saved[1]) else saved

    def check(self, sku, city, url, saved):
        key = (sku, city, product_path(url))
        if key in self.jobs:
            return True
        now = monotonic()
        if (not key[2] or (saved and saved[1] == today())
                or now < max(self.pause_until, self.failed_until.get(key, 0))):
            return False
        if len(self.jobs) < 3:
            self.jobs[key] = self.pool.submit(storefront_price, url, city)
        return True
