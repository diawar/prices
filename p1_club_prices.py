"""Read-only priceBonus snapshot used by the local price comparison."""

import argparse
import json
import runpy
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
from itertools import chain
from pathlib import Path
from tempfile import NamedTemporaryFile

from catalog_parser import price
from regional_prices import AS_OF_ZONE


SNAPSHOT = "over-p1-club-prices.json"


def load_club_prices(work):
    source = work / SNAPSHOT
    if not source.is_file():
        return {}
    data = json.loads(source.read_text(encoding="utf-8"))
    checked = date.fromisoformat(data["checked"]).isoformat()
    return {sku: (Decimal(amount), checked) for sku, amount in data["prices"].items()}


def load_kaspi_ids(work):
    source = work / SNAPSHOT
    return json.loads(source.read_text(encoding="utf-8")).get("kaspi_ids", {}) if source.is_file() else {}


def refresh_club_prices(fetch_page, catalog, target):
    page_size = 500
    first = fetch_page(0, page_size)
    page_count = int(first["totalPages"])
    total = int(first["totalElements"])
    seen, prices, kaspi_ids, loaded = set(), {}, {}, 0
    print(f"P1: {total} catalog rows, {page_count} pages", flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        pages = pool.map(lambda index: fetch_page(index, page_size), range(1, page_count))
        for index, page in enumerate(chain((first,), pages)):
            if int(page["currentPage"]) != index or int(page["totalElements"]) != total:
                raise ValueError("P1 catalog changed during the refresh.")
            for row in page["pageItems"]:
                loaded += 1
                sku = str(row.get("skuOver") or "").strip()
                if sku not in catalog:
                    continue
                if sku in seen:
                    raise ValueError("P1 returned a duplicate SKU.")
                seen.add(sku)
                if row.get("isArchived"):
                    continue
                if amount := price(row.get("priceBonus")):
                    prices[sku] = amount
                linked = [str(card.get("skuKaspi", "")) for card in (row.get("skuKaspi") or []) if card.get("isMain")]
                if len(linked) == 1 and linked[0].isascii() and linked[0].isdigit():
                    kaspi_ids[sku] = linked[0]
            if (index + 1) % 20 == 0 or index + 1 == page_count:
                print(f"P1: {index + 1}/{page_count} pages, {len(prices)} club prices", flush=True)
    if loaded != total or not prices:
        raise ValueError("The P1 snapshot is incomplete.")
    snapshot = {"checked": datetime.now(AS_OF_ZONE).date().isoformat(), "prices": prices, "kaspi_ids": kaspi_ids}
    with NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, suffix=".tmp", delete=False) as temp:
        temporary = Path(temp.name)
        json.dump(snapshot, temp, separators=(",", ":"))
    try:
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return len(prices), len(kaspi_ids)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--integration", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, default=Path("work/ast3-p1.json"))
    parser.add_argument("--work", type=Path, default=Path("work"))
    args = parser.parse_args()
    catalog = json.loads(args.catalog.read_text(encoding="utf-8-sig"))
    fetch = runpy.run_path(str(args.integration))["fetch"]
    count, linked_count = refresh_club_prices(fetch, catalog, args.work / SNAPSHOT)
    print(f"Saved {count} club prices and {linked_count} primary Kaspi codes from P1.", flush=True)
