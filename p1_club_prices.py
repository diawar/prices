"""Read-only P1 price and catalog snapshot used by the local comparison."""

import argparse
import json
import os
import runpy
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
from itertools import chain
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep
from urllib.error import HTTPError, URLError

from catalog_parser import price
from p1_client import p1_fetch
from regional_prices import AS_OF_ZONE


SNAPSHOT = "over-p1-club-prices.json"


class CatalogChanged(ValueError):
    pass


CITY_NAMES = {"almaty": "Алматы", "astana": "Астана", "pavlodar": "Павлодар"}


def load_snapshot(work):
    path = work / SNAPSHOT
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def load_club_prices(work, data=None):
    source = work / SNAPSHOT
    if not source.is_file():
        return {}
    data = data if data is not None else load_snapshot(work)
    checked = date.fromisoformat(data["checked"]).isoformat()
    return {sku: (Decimal(amount), checked) for sku, amount in data["prices"].items() if amount}


def load_kaspi_ids(work):
    source = work / SNAPSHOT
    return json.loads(source.read_text(encoding="utf-8")).get("kaspi_ids", {}) if source.is_file() else {}


def load_kaspi_catalog(work):
    source = work / SNAPSHOT
    if not source.is_file():
        return {}, {}
    data = json.loads(source.read_text(encoding="utf-8"))
    cards = data.get("kaspi_cards")
    if cards is None:
        cards = {sku: [code] for sku, code in data.get("kaspi_ids", {}).items()}
    return cards, data.get("kaspi_products", {})


def p1_snapshot_status(work):
    source = work / SNAPSHOT
    if not source.is_file():
        return {}
    data = json.loads(source.read_text(encoding="utf-8"))
    return data.get("p1_status", {})


def write_price_snapshot(target, snapshot):
    with NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, suffix=".tmp", delete=False) as temp:
        temporary = Path(temp.name)
        try:
            json.dump(snapshot, temp, separators=(",", ":"))
        except BaseException:
            temp.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def refresh_p1(catalog, target, integration=None):
    integration = os.environ.get("OVER_P1_INTEGRATION") or integration
    direct = bool(os.environ.get("P1_API_TOKEN", "").strip())
    if not direct and not integration:
        raise ValueError("Подключение P1 не настроено. Укажите P1_API_TOKEN.")
    fetch = p1_fetch() if direct else runpy.run_path(str(integration))["fetch"]
    page_sizes = (4000, 1500, 1500, 500)
    for attempt, size in enumerate(page_sizes, 1):
        try:
            return refresh_club_prices(fetch, catalog, target, page_size=size, direct=direct)
        except HTTPError as error:
            if error.code not in {400, 413, 422, 502, 503, 504} or attempt == len(page_sizes):
                raise
        except (CatalogChanged, URLError):
            if attempt == len(page_sizes):
                raise
        sleep(5 * attempt)


def refresh_club_prices(fetch_page, catalog, target, *, page_size=500, direct=False):
    first = fetch_page(0, page_size)
    page_count = int(first["totalPages"])
    total = int(first["totalElements"])
    if total < 1 or not 1 <= page_count <= 5000:
        raise ValueError("P1 вернул неожиданный размер каталога.")
    seen, prices, kaspi_ids, loaded = set(), {}, {}, 0
    kaspi_cards, kaspi_products = {}, {}
    products, regions, loans = {}, {}, {}
    specials, special_field_count = {}, 0
    print(f"P1: {total} catalog rows, {page_count} pages", flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        pages = pool.map(lambda index: fetch_page(index, page_size), range(1, page_count))
        for index, page in enumerate(chain((first,), pages)):
            if (int(page["currentPage"]), int(page["totalPages"]), int(page["totalElements"])) != (index, page_count, total):
                raise CatalogChanged("Каталог P1 изменился во время выгрузки.")
            for row in page["pageItems"]:
                loaded += 1
                sku = str(row.get("skuOver") or "").strip()
                if not sku:
                    continue
                if sku in seen:
                    raise CatalogChanged("P1 вернул повторяющийся SKU.")
                seen.add(sku)
                if row.get("isArchived"):
                    continue
                products[sku] = {k: str(row.get(field) or "") for k, field in (
                    ("name","name"), ("article","article"), ("brand","manufacturer"), ("category","category"))}
                if loan := price(row.get("priceLoan")):
                    loans[sku] = loan
                for item in row.get("overCityPrices") or ():
                    city = next((k for k,v in CITY_NAMES.items() if v == item.get("city")), None)
                    if city:
                        regions.setdefault(sku, {})[city] = {k:price(item.get(k)) for k in ("price","purchase","minimum","maximum")}
                if "priceSpecial" in row:
                    special_field_count += 1
                    if special := price(row["priceSpecial"]):
                        specials[sku] = special
                cards = row.get("skuKaspi") or []
                codes = {str(card.get("skuKaspi") or "").strip() for card in cards}
                codes = sorted(code for code in codes if code.isascii() and code.isdigit())
                if amount := price(row.get("priceBonus")):
                    prices[sku] = amount
                if not codes:
                    continue
                kaspi_cards[sku] = codes
                primary = {str(card.get("skuKaspi") or "").strip() for card in cards if card.get("isMain")}
                primary.intersection_update(codes)
                if len(primary) == 1:
                    kaspi_ids[sku] = next(iter(primary))
                if sku not in catalog:
                    kaspi_products[sku] = {"name": row.get("name"), "category": row.get("category"),
                                           "article": row.get("article"), "brand": row.get("manufacturer")}
            if (index + 1) % 20 == 0 or index + 1 == page_count:
                print(f"P1: {index + 1}/{page_count} pages, {len(prices)} club prices", flush=True)
    if loaded != total or not prices:
        raise ValueError("The P1 snapshot is incomplete.")
    checked = datetime.now(AS_OF_ZONE)
    snapshot = {"products":products,"regions":regions,"loans":loans,
                "checked": checked.date().isoformat(), "prices": prices, "kaspi_ids": kaspi_ids,
                "kaspi_cards": kaspi_cards, "kaspi_products": kaspi_products, "special_prices": specials,
                "p1_status": {"checked": checked.isoformat(timespec="seconds"), "direct": direct, "total": total,
                              "special_field_count": special_field_count, "special_count": len(specials)}}
    write_price_snapshot(target, snapshot)
    return len(prices), len(kaspi_ids)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--integration", type=Path, help="Legacy integration used when P1_API_TOKEN is unset.")
    parser.add_argument("--catalog", type=Path, default=Path("work/ast3-p1.json"))
    parser.add_argument("--work", type=Path, default=Path("work"))
    args = parser.parse_args()
    catalog = json.loads(args.catalog.read_text(encoding="utf-8-sig"))
    count, linked_count = refresh_p1(catalog, args.work / SNAPSHOT, args.integration)
    print(f"Saved {count} club prices and {linked_count} primary Kaspi codes from P1.", flush=True)
