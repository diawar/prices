"""Track retail price changes on a fixed sample of seller cards."""

import json
import logging
import sqlite3
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Event, Lock, Thread
from urllib.error import HTTPError

from lxml import etree

from catalog_parser import HOSTS, SHOPS, CardRemoved, Client, check_host, clean, price, read_card


CHECK_INTERVAL = 15 * 60
SAMPLE_SIZE = 12
HISTORY_DAYS = 7
WATCH_SHOPS = {**SHOPS, "dns": "DNS · Алматы"}
WATCH_HOSTS = HOSTS
PRIORITY_GROUPS = (
    "Ноутбуки", "Моноблоки", "Твердотельные диски (SSD)", "Материнские платы", "Процессоры",
    "Видеокарты", "Оперативная память", "Смартфоны", "Мыши", "Клавиатуры", "Маршрутизаторы", "Мониторы",
)
IN_STOCK = {"в наличии", "в наличии в алматы", "instock"}
logger = logging.getLogger(__name__)


def checked_at():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def identity_value(row, field):
    return clean(row.get(field)).casefold()


def source_stamp(raw):
    try:
        value = datetime.fromisoformat(raw)
    except (TypeError, ValueError):
        return ""
    return value.astimezone(timezone.utc).isoformat(timespec="seconds") if value.tzinfo else ""


@dataclass(frozen=True)
class Target:
    shop: str
    url: str
    field: str
    identifier: str
    article: str
    name: str
    category: str
    amount: str
    checked: str


def select_targets(rows, catalog, state):
    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        status, sku, _ = state(row)
        if (status not in {"auto", "manual"} or sku not in catalog or row["shop"] not in SHOPS
                or not (amount := price(row.get("price_kzt")))):
            continue
        identity = next((field for field in ("variant_id", "shop_sku", "article")
                         if identity_value(row, field)), None)
        if not identity:
            continue
        category = catalog[sku].get("category") or row.get("group") or "Без категории"
        target = Target(row["shop"], row["url"], identity, identity_value(row, identity),
                        row.get("article", ""), row["name"], category, amount, source_stamp(row.get("checked_utc")))
        in_stock = identity_value(row, "availability") in IN_STOCK
        groups[target.shop][category].append((in_stock, target))

    result = []
    priority = {name: i for i, name in enumerate(PRIORITY_GROUPS)}
    for shop in SHOPS:
        categories = groups[shop]
        # Pick one URL per category first, prefer cards with a public stock label.
        ranked = sorted(categories, key=lambda group: (not any(raw[0] for raw in categories[group]),
                                                       priority.get(group, len(priority)), -len(categories[group]), group))
        paths = set()
        for group in ranked:
            for _, candidate in sorted(categories[group], key=lambda entry: (not entry[0], entry[1].url)):
                if candidate.url not in paths:
                    result.append(candidate)
                    paths.add(candidate.url)
                    break
            if len(paths) >= SAMPLE_SIZE:
                break
        if len(paths) < SAMPLE_SIZE:
            remaining = [item for category in ranked for item in categories[category]]
            for _, candidate in sorted(remaining, key=lambda entry: (not entry[0], entry[1].url)):
                if candidate.url in paths:
                    continue
                result.append(candidate)
                paths.add(candidate.url)
                if len(paths) >= SAMPLE_SIZE:
                    break
    return result


def public_price(rows, target):
    old_article = target.article.strip().casefold()
    matches = []
    for row in rows:
        if identity_value(row, target.field) != target.identifier:
            continue
        current_article = identity_value(row, "article")
        if old_article and current_article and old_article != current_article:
            continue
        matches.append(row)
    if len(matches) != 1 or not (amount := price(matches[0].get("price_kzt"))):
        raise ValueError("Цена того же артикула не подтверждена.")
    return amount


def check_shop(shop, targets):
    client = Client(WATCH_HOSTS[shop], delay=1.2)
    observed = []
    failures = []
    consecutive = 0
    for target in targets:
        try:
            rows = read_card(client, shop, target.url)
            if shop == "sulpak":
                rows = [row for row in rows if row["availability"] == "InStock"]
            amount = public_price(rows, target)
        except CardRemoved:
            failures.append("Карточка снята с витрины")
            consecutive = 0
        except HTTPError as error:
            failures.append(f"HTTP {error.code}")
            consecutive += 1
        except OSError:
            failures.append("Сайт не ответил")
            consecutive += 1
        except (ValueError, etree.LxmlError):
            failures.append("Цена карточки не подтверждена")
            consecutive = 0
        else:
            observed.append((target, amount, checked_at()))
            consecutive = 0
        if consecutive >= 3:
            break
    return observed, failures


def record_round(db, shop, targets, observed, failures, started, *, unavailable=0):
    changes = 0
    with db:
        for target, amount, detected in observed:
            if target.checked and Decimal(amount) != Decimal(target.amount):
                db.execute("""INSERT INTO changes
                    (shop,url,name,category,article,old_amount,new_amount,previous_at,detected_at)
                    VALUES (?,?,?,?,?,?,?,?,?)""",
                           (shop, target.url, target.name, target.category, target.article,
                            target.amount, amount, target.checked, detected))
                changes += 1
            db.execute("UPDATE targets SET amount=?, checked=? WHERE shop=? AND url=?",
                       (amount, detected, shop, target.url))
        successful = len(observed) + unavailable
        skipped = len(targets) - successful - len(failures)
        db.execute("INSERT INTO rounds VALUES (?,?,?,?,?,?)",
                   (started, shop, successful, changes, len(failures), skipped))
        issue = failures[-1] if failures else f"Нет в наличии · {unavailable}" if unavailable else ""
        db.execute("INSERT OR REPLACE INTO shops VALUES (?,?,?,?,?,?,?)",
                   (shop, checked_at(), successful, changes, len(failures), skipped, issue))
    return changes


class PriceWatch:
    def __init__(self, work):
        self.path = work / "price-watch.sqlite"
        self.lock = Lock()
        self.wake = Event()
        self.requested = False
        self.running = False
        self.problem = ""
        with closing(self.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS targets (
                    shop TEXT, url TEXT, field TEXT, identifier TEXT, article TEXT, name TEXT, category TEXT,
                    amount TEXT NOT NULL, checked TEXT NOT NULL, PRIMARY KEY(shop, url)
                );
                CREATE TABLE IF NOT EXISTS shops (
                    shop TEXT PRIMARY KEY, checked TEXT NOT NULL, successful INTEGER NOT NULL,
                    changed INTEGER NOT NULL, failed INTEGER NOT NULL, skipped INTEGER NOT NULL, issue TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rounds (
                    started_at TEXT NOT NULL, shop TEXT NOT NULL, successful INTEGER NOT NULL,
                    changed INTEGER NOT NULL, failed INTEGER NOT NULL, skipped INTEGER NOT NULL,
                    PRIMARY KEY(started_at, shop)
                );
                CREATE TABLE IF NOT EXISTS changes (
                    id INTEGER PRIMARY KEY, shop TEXT NOT NULL, url TEXT NOT NULL, name TEXT NOT NULL,
                    category TEXT NOT NULL, article TEXT NOT NULL, old_amount TEXT NOT NULL, new_amount TEXT NOT NULL,
                    previous_at TEXT NOT NULL, detected_at TEXT NOT NULL
                );
            """)
            saved = dict(db.execute("SELECT key, value FROM settings"))
        self.enabled = saved.get("enabled") == "1"
        last = saved.get("last_round")
        elapsed = time.time() - datetime.fromisoformat(last).timestamp() if last else CHECK_INTERVAL
        self.next_run = time.monotonic() + max(0, CHECK_INTERVAL - elapsed)
        Thread(target=self.loop, daemon=True, name="competitor-price-watch").start()

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        return db

    def has_sample(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT 1 FROM targets LIMIT 1").fetchone() is not None

    def seed(self, targets):
        with closing(self.connect()) as db, db:
            db.executemany(
                "INSERT OR IGNORE INTO targets VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(t.shop, t.url, t.field, t.identifier, t.article, t.name, t.category, t.amount, t.checked)
                 for t in targets],
            )

    def command(self, action):
        if action not in {"start", "pause", "check"}:
            raise ValueError("Неизвестное действие.")
        if action != "pause" and not self.has_sample():
            raise ValueError("Для наблюдения пока нет сопоставленных товаров с ценами.")
        with self.lock:
            if action in {"start", "pause"}:
                self.enabled = action == "start"
                if not self.enabled:
                    self.requested = False
                with closing(self.connect()) as db, db:
                    db.execute("INSERT OR REPLACE INTO settings VALUES ('enabled', ?)", (str(int(self.enabled)),))
            if action in {"start", "check"} and not self.running:
                self.requested = True
            self.wake.set()
        return self.snapshot()

    def snapshot(self):
        with self.lock:
            enabled, running, next_run, problem = self.enabled, self.running or self.requested, self.next_run, self.problem
        with closing(self.connect()) as db:
            tracked = dict(db.execute("SELECT shop, COUNT(*) FROM targets GROUP BY shop"))
            states = {row["shop"]: dict(row) for row in db.execute("SELECT * FROM shops")}
            since = (datetime.now(timezone.utc) - timedelta(days=HISTORY_DAYS)).isoformat(timespec="seconds")
            history = {row["shop"]: dict(row) for row in db.execute("""
                SELECT shop, COUNT(*) AS rounds, SUM(changed > 0) AS changing_rounds,
                    SUM(failed > 0 OR skipped > 0) AS incomplete_rounds, MIN(started_at) AS tracking_since
                FROM rounds WHERE started_at >= ? GROUP BY shop
            """, (since,))}
            changes = [dict(row) for row in db.execute("SELECT * FROM changes ORDER BY id DESC LIMIT 100")]
            latest = {row["shop"]: row["stamp"] for row in
                      db.execute("SELECT shop, MAX(detected_at) AS stamp FROM changes GROUP BY shop")}
        shops = [
            {**states.get(shop, {}), **history.get(shop, {}), "shop": shop, "name": name, "tracked": tracked.get(shop, 0),
             "last_change": latest.get(shop, "")}
            for shop, name in WATCH_SHOPS.items()
        ]
        for change in changes:
            change["seller"] = WATCH_SHOPS[change["shop"]]
        return dict(enabled=enabled, running=running, problem=problem, shops=shops, changes=changes,
                    next_in=max(0, round(next_run - time.monotonic())) if enabled and not running else None)

    def loop(self):
        while True:
            with self.lock:
                self.wake.clear()
                remaining = self.next_run - time.monotonic()
                run = self.requested or (self.enabled and remaining <= 0)
                if run:
                    self.requested = False
                    self.running = True
                    self.problem = ""
                wait = max(0, remaining) if self.enabled else None
            if not run:
                self.wake.wait(wait)
                continue
            try:
                self.check()
            except (OSError, sqlite3.Error, ValueError):
                logger.exception("Competitor price check failed")
                with self.lock:
                    self.problem = "Проверку не удалось завершить."
            finally:
                with self.lock:
                    self.running = False
                    self.next_run = time.monotonic() + CHECK_INTERVAL

    def check(self):
        started = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        grouped = defaultdict(list)
        with closing(self.connect()) as db:
            for row in db.execute("SELECT * FROM targets WHERE shop != 'dns' ORDER BY shop, category, url"):
                target = Target(**dict(row))
                check_host(target.url, WATCH_HOSTS[target.shop])
                grouped[target.shop].append(target)
            with ThreadPoolExecutor(max_workers=len(WATCH_HOSTS)) as pool:
                jobs = {pool.submit(check_shop, shop, targets): shop for shop, targets in grouped.items()}
                for job in as_completed(jobs):
                    shop = jobs[job]
                    observed, failures = job.result()
                    record_round(db, shop, grouped[shop], observed, failures, started)
            with db:
                db.execute("INSERT OR REPLACE INTO settings VALUES ('last_round', ?)", (checked_at(),))
