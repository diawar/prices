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

from p1_club_prices import load_kaspi_catalog, load_kaspi_ids
from regional_prices import AS_OF_ZONE
from catalog_parser import price


DATABASE = "kaspi-bonus.sqlite"
VERIFIED_LINKS = "kaspi-verified-links.json"
BASE = "https://kaspi.kz"
SELLER = "Kaspi"
CITY_IDS = {"almaty": "750000000", "astana": "710000000", "pavlodar": "551010000"}
PAGE_SIZE = 50
QUOTE_RULES = 2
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
            if day not in days:
                continue
            if option.get("interCity") is not False and not (
                option.get("interCity") is True and method in {"TO_DOOR", "POSTOMAT"}
            ):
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
        f"{BASE}/yml/offer-view/offers/{code}", data=json.dumps(payload).encode(),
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
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS delivery_quotes (
            code TEXT, city TEXT, checked TEXT NOT NULL, payload TEXT NOT NULL,
            rules INTEGER NOT NULL DEFAULT 1, seen_at TEXT NOT NULL DEFAULT '', PRIMARY KEY(code, city)
        )""")
        columns = {column[1] for column in db.execute("PRAGMA table_info(delivery_quotes)")}
        if "rules" not in columns:
            db.execute("ALTER TABLE delivery_quotes ADD COLUMN rules INTEGER NOT NULL DEFAULT 1")
        if "seen_at" not in columns:
            db.execute("ALTER TABLE delivery_quotes ADD COLUMN seen_at TEXT NOT NULL DEFAULT ''")
    return db


def load_kaspi_quotes(work, by_code, city=None):
    source = work / DATABASE
    if not by_code or not source.is_file():
        return {}
    selection = "SELECT code, city, checked, payload FROM delivery_quotes WHERE checked BETWEEN ? AND ? AND rules=?"
    today = datetime.now(AS_OF_ZONE).date()
    params = ((today-timedelta(days=1)).isoformat(),today.isoformat(),QUOTE_RULES)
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
            if quote and quote.get("receipt_date") not in {today.isoformat(),(today+timedelta(days=1)).isoformat()}:
                continue
            if quote:
                quote.update(cash=Decimal(quote["cash"]), bonus=Decimal(quote["bonus"]) if quote["bonus"] else None,
                             fee=Decimal(quote["fee"]) if quote["fee"] is not None else None, checked=checked)
                quote["net"] = bonus_price(quote)
            previous = quotes[sku].get(city)
            if not previous or (quote and quote_order(quote) < quote_order(previous)):
                quotes[sku][city] = quote
    return quotes


def bonus_price(quote):
    if quote and quote.get("bonus") is not None:
        return quote["cash"] - quote["bonus"]
    return None


def quote_order(quote):
    return (quote["cash"], quote["bonus"] is None, -(quote["bonus"] or 0),
            quote["fee"] is None, quote["fee"] or 0, quote["url"])


def kaspi_assignments(work, catalog):
    links, _ = load_kaspi_catalog(work)
    counts = Counter(code for codes in links.values() for code in codes)
    by_code = {code: sku for sku, codes in links.items() if sku in catalog for code in codes if counts[code] == 1}
    verified_path = work / VERIFIED_LINKS
    if verified_path.is_file():
        verified = json.loads(verified_path.read_text(encoding="utf-8"))
        for code, record in verified.items():
            sku = record["sku"]
            if (counts[code] > 1 and code in links.get(sku, ()) and sku in catalog
                    and record["article"] == catalog[sku].get("article")):
                by_code[code] = sku
    return by_code


def kaspi_offers(work, catalog, city=None):
    for sku, cities in load_kaspi_quotes(work, kaspi_assignments(work, catalog), city).items():
        for region, quote in cities.items():
            if quote:
                yield sku, region, {**quote, "merchant": quote["seller"], "seller": SELLER, "price": quote["net"]}


def kaspi_coverage(work, links):
    source = work / DATABASE
    codes = {code for assigned in links.values() for code in assigned}
    counts = Counter()
    if codes and source.is_file():
        checked = datetime.now(AS_OF_ZONE).date().isoformat()
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            fields = {column[1] for column in db.execute("PRAGMA table_info(delivery_quotes)")}
            if "rules" in fields:
                rows = db.execute("SELECT code, city FROM delivery_quotes WHERE checked=? AND rules=?",
                                  (checked, QUOTE_RULES))
                counts.update(city for code, city in rows if code in codes)
    return len(codes), counts


def refresh(work, catalog, categories, requested, cities, limit, *, existing_sample=False, force=False,
            all_linked=False, checked_after=None):
    if all_linked:
        links, _ = load_kaspi_catalog(work)
        active = {code for codes in links.values() for code in codes}
        chosen_codes = active
    else:
        linked = unique_ids(work, catalog)
        active = set(linked.values())
        groups = defaultdict(list)
        for sku in linked:
            if (group := catalog[sku].get("category")) in categories:
                groups[group].append(sku)
        chosen = set(requested).intersection(linked)
        for skus in groups.values():
            chosen.update(sorted(skus, key=int, reverse=True)[:limit])
        chosen_codes = {linked[sku] for sku in chosen}
    if not active:
        raise ValueError("No Kaspi SKU mappings from P1.")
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

    workers = 3 if all_linked else 4
    batch_size = 3 * workers
    with closing(connect_quotes(work)) as db, ThreadPoolExecutor(max_workers=workers) as pool:
        checked = datetime.now(AS_OF_ZONE).date().isoformat()
        existing = set() if force else set(db.execute(
            "SELECT code, city FROM delivery_quotes WHERE checked=? AND rules=?", (checked, QUOTE_RULES)))
        if checked_after is not None:
            after = datetime.fromisoformat(checked_after).astimezone(AS_OF_ZONE)
            cutoff = after.isoformat(timespec="seconds")
            # Earlier versions stamped successful offers inside their public quote.
            existing = set(db.execute("""
                SELECT code, city FROM delivery_quotes WHERE checked>=? AND rules=? AND
                (seen_at>=? OR (seen_at='' AND json_extract(payload, '$.observed')>=?))
            """, (after.date().isoformat(), QUOTE_RULES, cutoff, after.isoformat(timespec="minutes"))))
        planned = {(code, city) for code in chosen_codes for city in cities}
        if existing_sample:
            tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table in {"quotes", "same_day_quotes", "delivery_quotes"} & tables:
                planned.update((code, city) for code, city in db.execute(f"SELECT code, city FROM {table}")
                               if code in active and city in cities)
        jobs = sorted(planned - existing)
        if all_linked:
            # Check newly linked P1 products in all cities before revisiting known offers.
            prior = set(db.execute("SELECT DISTINCT code,city FROM delivery_quotes"))
            jobs.sort(key=prior.__contains__)
        if checked_after is not None:
            counts["already_checked"] = len(planned & existing)
        print(f"Kaspi: {len(jobs)} card-city checks for today or tomorrow", flush=True)
        for start in range(0, len(jobs), batch_size):
            batch = list(pool.map(observe, jobs[start:start + batch_size]))
            for _, quote, _, error in batch:
                counts[error or ("bonus" if quote.get("bonus") else "no_bonus" if quote else "no_offer")] += 1
            with db:
                seen_at = datetime.now(AS_OF_ZONE).isoformat(timespec="seconds")
                db.executemany("INSERT OR REPLACE INTO delivery_quotes (code, city, checked, payload, rules, seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                               [(code, city, checked, json.dumps(quote, ensure_ascii=False), QUOTE_RULES, seen_at)
                                for (code, city), quote, checked, _ in batch if quote is not None])
            if start % (120 if all_linked else 36) == 0 or start + batch_size >= len(jobs):
                print(f"{min(start + batch_size, len(jobs))}/{len(jobs)}", dict(counts), flush=True)
            access_errors = sum(error in {"403", "503"} for _, _, _, error in batch)
            if any(error == "429" for _, _, _, error in batch) or access_errors * 2 >= len(batch):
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
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--existing-sample", action="store_true")
    scope.add_argument("--all-linked", action="store_true", help="Check every distinct Kaspi code linked from P1.")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    catalog = json.loads((args.work / "ast3-p1.json").read_text(encoding="utf-8-sig"))
    categories = args.category if args.category is not None else (
        () if args.sku or args.existing_sample or args.all_linked else DEFAULT_CATEGORIES)
    print(dict(refresh(args.work, catalog, categories, args.sku, args.city or CITY_IDS, args.limit,
                       existing_sample=args.existing_sample, force=args.force, all_linked=args.all_linked)), flush=True)
