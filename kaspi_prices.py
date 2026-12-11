"""Read Kaspi offers for today or tomorrow and keep Gold-payment comparisons by city."""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from p1_club_prices import load_kaspi_ids
from regional_prices import AS_OF_ZONE
from catalog_parser import price


DATABASE = "kaspi-bonus.sqlite"
BASE = "https://kaspi.kz"
SELLER = "Kaspi"
CITY_IDS = {"almaty": "750000000", "astana": "710000000", "pavlodar": "551010000"}
PAGE_SIZE = 50
RECEIPT_METHODS = ("PICKUP", "TO_DOOR", "POSTOMAT", "EXPRESS")
DEFAULT_CATEGORIES = (
    "Твердотельные диски (SSD)", "Жесткие диски 3.5\" (для ПК)", "Материнские платы", "Процессоры",
    "Видеокарты", "Ноутбуки", "Моноблоки", "Мыши", "Смартфоны", "Маршрутизаторы", "Мониторы",
    "Коммутаторы", "Беспроводные точки доступа", "Блоки питания", "Оперативная память", "Клавиатуры",
    "Наушники и гарнитуры", "Пылесосы", "Роботы-пылесосы", "Холодильники", "Стиральные машины",
    "Чайники и термопоты",
)


def unique_ids(work, catalog):
    linked = load_kaspi_ids(work)
    counts = Counter(linked.values())
    return {sku: code for sku, code in linked.items() if sku in catalog and counts[code] == 1}


def source_url(code, city):
    return f"{BASE}/shop/p/-{code}/?" + urlencode({"c": CITY_IDS[city]})


def gold_bonus(offer, base_price):
    badges = [
        badge for badge in (offer.get("badges") or [])
        if badge.get("type") == "BONUS" and "GOLD" in (badge.get("paymentModes") or [])
    ]
    amounts = [Decimal(amount) for badge in badges if (amount := price(badge.get("bonusInCurrency")))]
    net = price(offer.get("priceMinusBonus"))
    if net:
        bonus = base_price - Decimal(net)
        if bonus > 0 and (bonus in amounts or bonus == sum(amounts)):
            return str(bonus)
    return str(amounts[0]) if len(amounts) == 1 and not net and amounts[0] < base_price else ""


def day_of_receipt(stamp):
    try:
        value = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return None
    return value.astimezone(AS_OF_ZONE).date() if value.tzinfo is not None else None


def receipt_fee(method, option):
    if method == "PICKUP":
        return Decimal(0)
    amount = option.get("deliveryCost")
    if amount == 0 or amount in {"0", "0.0", "0.00"}:
        return Decimal(0)
    return Decimal(parsed) if (parsed := price(amount)) else None


def cheapest_for_receipt(offers, code, city, observed):
    candidates = []
    days = {observed.date(), observed.date() + timedelta(days=1)}
    for offer in offers:
        if (str(offer.get("masterSku")) != code or offer.get("preorder") not in (None, 0, "0")
                or not (amount := price(offer.get("price")))):
            continue
        options = offer.get("deliveryOptions") or {}
        base = Decimal(amount)
        gold = gold_bonus(offer, base)
        for method in RECEIPT_METHODS:
            option = options.get(method) or {}
            day = day_of_receipt(option.get("delivery"))
            if option.get("interCity") is not False or day not in days:
                continue
            if method == "PICKUP" and not offer.get("pointsWithAvailability"):
                continue
            fee = receipt_fee(method, option)
            rank = (base, not gold, -Decimal(gold or "0"), fee is None, fee or Decimal(0))
            candidates.append((rank, offer, method, gold, fee, day))
    if not candidates:
        return {}
    rank, offer, method, gold, fee, day = min(candidates, key=lambda item: item[0])
    return dict(cash=str(rank[0]), bonus=gold, seller=offer.get("merchantName") or "Kaspi",
                url=source_url(code, city), method=method, fee=str(fee) if fee is not None else None,
                receipt_date=day.isoformat(), observed=observed.isoformat(timespec="minutes"))


def fetch_offer_page(code, city, page):
    payload = {
        "cityId": CITY_IDS[city], "id": code, "limit": PAGE_SIZE, "page": page,
        "product": {"brand": "", "categoryCodes": []}, "sortOption": "PRICE", "filters": {},
    }
    request = Request(
        f"{BASE}/yml/offer-view/offers/{code}",
        data=json.dumps(payload).encode(),
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json",
                 "Content-Type": "application/json", "Referer": source_url(code, city)},
    )
    with urlopen(request, timeout=15) as response:
        return json.load(response, parse_float=str)


def fetch_quote(code, city):
    first = fetch_offer_page(code, city, 0)
    offers = list(first["offers"])
    total = int(first.get("total", len(offers)))
    for page in range(1, (total + PAGE_SIZE - 1) // PAGE_SIZE):
        offers.extend(fetch_offer_page(code, city, page)["offers"])
    if len(offers) < total:
        raise ValueError("Incomplete Kaspi offers.")
    observed = datetime.now(AS_OF_ZONE)
    return cheapest_for_receipt(offers, code, city, observed), observed.date().isoformat()


def connect_quotes(work):
    db = sqlite3.connect(work / DATABASE, timeout=10)
    db.execute("""CREATE TABLE IF NOT EXISTS delivery_quotes (
        code TEXT, city TEXT, checked TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(code, city)
    )""")
    return db


def load_kaspi_quotes(work, linked, city=None):
    source = work / DATABASE
    if not linked or not source.is_file():
        return {}
    by_code = {code: sku for sku, code in linked.items()}
    selection = "SELECT code, city, checked, payload FROM delivery_quotes WHERE checked = ?"
    params = (datetime.now(AS_OF_ZONE).date().isoformat(),)
    if city:
        selection += " AND city = ?"
        params += (city,)
    quotes = defaultdict(dict)
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='delivery_quotes' AND type='table'").fetchone()
        if not exists:
            return {}
        for code, city, checked, raw in db.execute(selection, params):
            sku = by_code.get(code)
            if sku is None:
                continue
            quote = json.loads(raw)
            if quote:
                quote.update(cash=Decimal(quote["cash"]), bonus=Decimal(quote["bonus"]) if quote["bonus"] else None,
                             fee=Decimal(quote["fee"]) if quote["fee"] is not None else None, checked=checked)
                quote["net"] = bonus_price(quote)
            quotes[sku][city] = quote
    return quotes


def bonus_price(quote):
    if quote and quote.get("bonus") is not None:
        return quote["cash"] - quote["bonus"]
    return None


def kaspi_offers(work, catalog, city=None):
    for sku, cities in load_kaspi_quotes(work, unique_ids(work, catalog), city).items():
        for region, quote in cities.items():
            if quote:
                yield sku, region, {**quote, "merchant": quote["seller"], "seller": SELLER, "price": quote["net"]}


def refresh(work, catalog, categories, requested, cities, limit, *, existing_sample=False, force=False):
    linked = unique_ids(work, catalog)
    if not linked:
        raise ValueError("No unique Kaspi SKU mappings from P1.")
    groups = defaultdict(list)
    for sku in linked:
        if sku in catalog and (group := catalog[sku].get("category")) in categories:
            groups[group].append(sku)
    chosen = {sku for sku in requested if sku in linked}
    if categories:
        for skus in groups.values():
            chosen.update(sorted(skus, key=int, reverse=True)[:limit])
    counts = Counter()

    def observe(task):
        code, city = task
        try:
            quote, checked = fetch_quote(code, city)
            return task, quote, checked, ""
        except HTTPError as exc:
            return task, None, "", str(exc.code)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return task, None, "", type(exc).__name__

    with closing(connect_quotes(work)) as db, ThreadPoolExecutor(max_workers=4) as pool:
        checked = datetime.now(AS_OF_ZONE).date().isoformat()
        existing = set() if force else set(db.execute("SELECT code, city FROM delivery_quotes WHERE checked=?", (checked,)))
        planned = {(linked[sku], city) for sku in chosen for city in cities}
        if existing_sample:
            tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            active = set(linked.values())
            for table in {"quotes", "same_day_quotes", "delivery_quotes"} & tables:
                planned.update((code, city) for code, city in db.execute(f"SELECT code, city FROM {table}")
                               if code in active and city in cities)
        jobs = sorted(planned - existing)
        print(f"Kaspi: {len(jobs)} card-city checks for today or tomorrow", flush=True)
        for start in range(0, len(jobs), 12):
            batch = list(pool.map(observe, jobs[start:start + 12]))
            for _, quote, _, error in batch:
                counts[error or ("bonus" if quote.get("bonus") else "no_bonus" if quote else "no_offer")] += 1
            with db:
                db.executemany("INSERT OR REPLACE INTO delivery_quotes VALUES (?, ?, ?, ?)",
                               [(code, city, checked, json.dumps(quote, ensure_ascii=False))
                                for (code, city), quote, checked, _ in batch if quote is not None])
            if start % 36 == 0 or start + 12 >= len(jobs):
                print(f"{min(start + 12, len(jobs))}/{len(jobs)}", dict(counts), flush=True)
            if sum(error in {"429", "503"} for _, _, _, error in batch) >= 6:
                print("Kaspi temporarily unavailable; partial results saved.", flush=True)
                break
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=Path("work"))
    parser.add_argument("--category", action="append")
    parser.add_argument("--sku", action="append", default=[])
    parser.add_argument("--city", action="append", choices=CITY_IDS)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--existing-sample", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    catalog = json.loads((args.work / "ast3-p1.json").read_text(encoding="utf-8-sig"))
    categories = args.category if args.category is not None else (() if args.sku or args.existing_sample else DEFAULT_CATEGORIES)
    print(dict(refresh(args.work, catalog, categories, args.sku, args.city or CITY_IDS, args.limit,
                       existing_sample=args.existing_sample, force=args.force)), flush=True)
