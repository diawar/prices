"""Server-side daily refresh of the prices used by the comparison desk."""

import json
import logging
import sqlite3
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import datetime, time, timedelta
from threading import Event, Thread
from urllib.error import HTTPError

from lxml import etree

from catalog_parser import (DELISTED, HOSTS, SHOPS, CardRemoved, Client, price,
                            CollectionInProgress, collection_lock, read_card)
from kaspi_prices import CITY_IDS, refresh as refresh_kaspi
from p1_club_prices import CatalogChanged, SNAPSHOT, refresh_p1
from p1_special_prices import SpecialPriceUnavailable, refresh_special_prices
from price_watch import checked_at
from regional_prices import AS_OF_ZONE, city_stock
from whitewind_stock import read_stock, refresh_cities
from urllib.parse import urlsplit


SOURCES = {"p1": "OVER · P1", "p1_special": "OVER · спеццены P1", **SHOPS, "kaspi": "Kaspi"}
CATALOG_CACHE = "catalog_daily.sqlite"
CATALOG_CACHES = ("catalog_full.sqlite", "catalog_extra.sqlite", CATALOG_CACHE)
CARD_ERRORS = (ValueError, OSError, etree.LxmlError)
logger = logging.getLogger(__name__)


def sellable(row, stock):
    if row.get("error") or not price(row.get("price_kzt")):
        return False
    if row["shop"] == "whitewind":
        return bool(city_stock(row, stock))
    return (row.get("availability") or "").strip().casefold() in {"в наличии", "instock"}


def active_cards(work, client, shop, url):
    rows = read_card(client, shop, url)
    stock = read_stock(work / "catalog_extra.sqlite", urlsplit(url).path) if shop == "whitewind" else None
    valid = [row for row in rows if sellable(dict(row, shop=shop, url=url), stock)]
    if not valid:
        raise CardRemoved("Нет подтверждённого наличия или цены")
    return valid


class DailyPrices:
    def __init__(self, work):
        self.work = work
        self.settings = work / "daily-refresh.json"
        self.history = work / "daily-refresh.sqlite"
        self.worker = None
        self.slot = None
        self.stock_day = None
        self.stock_worker = None
        self.refreshing = {shop: Event() for shop in SHOPS}
        if self.settings.is_file():
            self.enabled_time()
            with closing(sqlite3.connect(self.history)) as db:
                db.executescript("""
                    CREATE TABLE IF NOT EXISTS runs (slot TEXT PRIMARY KEY, started TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS results (
                        slot TEXT, source TEXT, state TEXT, detail TEXT, PRIMARY KEY(slot, source)
                    );
                    UPDATE results SET state='interrupted', detail='Сервер перезапущен во время обновления'
                    WHERE state IN ('waiting', 'running');
                """)

    def enabled_time(self):
        if not self.settings.is_file():
            return None, None
        data = json.loads(self.settings.read_text(encoding="utf-8-sig"))
        return time.fromisoformat(data["time"]), data.get("p1_integration")

    def dns_enabled(self):
        return self.settings.is_file() and json.loads(
            self.settings.read_text(encoding="utf-8-sig")).get("dns_catalog") is True

    def snapshot(self):
        hour, _ = self.enabled_time()
        if hour is None:
            return {"enabled": False}
        now = datetime.now(AS_OF_ZONE)
        due = datetime.combine(now.date(), hour, AS_OF_ZONE)
        with closing(sqlite3.connect(self.history)) as db:
            last = db.execute("SELECT slot, started FROM runs ORDER BY slot DESC LIMIT 1").fetchone()
            results = dict((source, (state, detail)) for source, state, detail in db.execute(
                "SELECT source, state, detail FROM results WHERE slot=?", (last[0],))) if last else {}
        if last and last[0] == now.date().isoformat():
            due += timedelta(days=1)
        return dict(enabled=True, next=due.isoformat(), time=hour.strftime("%H:%M"), started=last[1] if last else "",
                    sources=[dict(name=name, state=results.get(key, ("", ""))[0], detail=results.get(key, ("", ""))[1])
                             for key, name in SOURCES.items()])

    def tick(self, desk):
        now = datetime.now(AS_OF_ZONE)
        slot = now.date().isoformat()
        if self.history.is_file() and slot != self.stock_day and (not self.stock_worker or not self.stock_worker.is_alive()):
            self.stock_day = slot
            def update_stock():
                try:
                    refresh_cities(self.work / "catalog_extra.sqlite")
                except Exception:
                    logger.exception("Whitewind stock refresh failed")
            self.stock_worker = Thread(target=update_stock, daemon=True, name="city-stock")
            self.stock_worker.start()
        if slot == self.slot or (self.worker and self.worker.is_alive()) or not self.history.is_file():
            return
        hour, integration = self.enabled_time()
        if hour is None or now.time() < hour:
            return
        with closing(sqlite3.connect(self.history)) as db, db:
            started = checked_at()
            claimed = db.execute("INSERT OR IGNORE INTO runs VALUES (?, ?)", (slot, started)).rowcount
            if claimed:
                db.executemany("INSERT INTO results VALUES (?, ?, 'waiting', '')", [(slot, source) for source in SOURCES])
                sources = set(SOURCES)
            else:
                started, = db.execute("SELECT started FROM runs WHERE slot=?", (slot,)).fetchone()
                existing = dict(db.execute("SELECT source,state FROM results WHERE slot=?", (slot,)))
                missing = SOURCES.keys() - existing.keys()
                db.executemany("INSERT INTO results VALUES (?, ?, 'waiting', '')", [(slot, source) for source in missing])
                sources = missing | {source for source, state in existing.items() if state == "interrupted"}
                db.execute("UPDATE results SET state='waiting', detail='' WHERE slot=? AND state='interrupted'", (slot,))
        self.slot = slot
        if self.dns_enabled():
            try:
                dns = desk.dns_catalog.status()
                if not dns["running"] and dns["date"] != slot:
                    desk.dns_catalog.run()
            except (ValueError, OSError) as error:
                logger.warning("DNS: %s", error)
        if not sources:
            return
        try:
            desk.sync()
            targets = defaultdict(set)
            for row in desk.rows.values():
                status, sku, _ = desk.state(row)
                if status in {"auto", "manual", "outlier"} and sku in desk.catalog:
                    targets[row["shop"]].add(row["url"])
        except (ValueError, OSError, sqlite3.Error):
            logger.exception("Could not load the comparison catalog for daily refresh")
            for source in sources:
                self.result(slot, source, "incomplete", "Не удалось загрузить каталог")
            return
        self.worker = Thread(target=self.run,
                             args=(slot, started, sources, integration, desk.catalog, targets),
                             daemon=True, name="daily-price-refresh")
        self.worker.start()

    def result(self, slot, source, state, detail=""):
        with closing(sqlite3.connect(self.history, timeout=15)) as db, db:
            db.execute("UPDATE results SET state=?, detail=? WHERE slot=? AND source=?", (state, detail, slot, source))

    def run_source(self, slot, source, job):
        self.result(slot, source, "running")
        try:
            complete, detail = job()
        except Exception as error:
            logger.error("Daily price refresh failed for %s (%s)", source, type(error).__name__)
            if isinstance(error, HTTPError):
                detail = f"P1 не разрешил чтение (HTTP {error.code})" if source == "p1" and error.code in (401, 403) else f"HTTP {error.code}"
            else:
                detail = f"Обновление не завершилось ({type(error).__name__})"
            complete = False
        self.result(slot, source, "done" if complete else "incomplete", detail)

    def run(self, slot, started, sources, integration, catalog, targets):
        def p1_then_kaspi():
            if "p1" in sources:
                self.run_source(slot, "p1", lambda: self.refresh_p1(integration, catalog))
            if "p1_special" in sources:
                self.run_source(slot, "p1_special", lambda: self.refresh_special(integration, catalog))
            if "kaspi" in sources:
                self.run_source(slot, "kaspi", lambda: self.refresh_kaspi(catalog, started))

        with ThreadPoolExecutor(max_workers=len(SOURCES) - 1) as pool:
            jobs = [pool.submit(p1_then_kaspi)]
            for shop in SHOPS.keys() & sources:
                job = lambda shop=shop: self.refresh_cards(shop, targets[shop], started)
                jobs.append(pool.submit(self.run_source, slot, shop, job))
            for job in as_completed(jobs):
                job.result()

    def refresh_p1(self, integration, catalog):
        try:
            count, _ = refresh_p1(catalog, self.work / SNAPSHOT, integration)
        except CatalogChanged:
            return False, "Каталог P1 менялся во время выгрузки. Сохранены предыдущие цены."
        except ValueError as error:
            return False, str(error)
        return True, f"Клубных цен: {count}"

    def refresh_special(self, integration, catalog):
        try:
            count, total = refresh_special_prices(self.work, catalog, integration)
        except SpecialPriceUnavailable as error:
            return False, str(error)
        return True, f"Получено спеццен: {count} из {total} SKU"

    def refresh_kaspi(self, catalog, started):
        stats = refresh_kaspi(self.work, catalog, (), (), CITY_IDS, 0, all_linked=True, checked_after=started)
        checked = sum(stats[key] for key in ("bonus", "no_bonus", "no_offer", "already_checked"))
        errors = sum(stats.values()) - checked
        return not errors and bool(checked), f"Проверок по городам: {checked}, ошибок: {errors}"

    def discovery_cache(self, shop, started, stale=None):
        recent = (datetime.fromisoformat(started) - timedelta(hours=24)).isoformat(timespec="seconds")
        latest = {}
        for name in CATALOG_CACHES:
            path = self.work / name
            if not path.is_file():
                continue
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
                for url, stamp, error in db.execute("SELECT url,stamp,error FROM cards WHERE shop=?", (shop,)):
                    if url not in latest or stamp >= latest[url][0]:
                        latest[url] = (stamp, error)
        if stale is not None:
            stale.update(url for url,(stamp,error) in latest.items() if not error and stamp < recent)
        return {url for url, (stamp, error) in latest.items() if not error
                or (stamp >= recent and error == DELISTED)}

    def refresh_cards(self, shop, urls, started):
        if not urls:
            return False, "Нет связанных карточек"
        self.refreshing[shop].set()
        try:
            with collection_lock(self.work, shop, timeout=160):
                return self.collect_cards(shop, urls, started)
        except CollectionInProgress as error:
            return False, str(error)
        finally:
            self.refreshing[shop].clear()

    def collect_cards(self, shop, urls, started):
        client = Client(HOSTS[shop], delay=1.5)
        failures = {}
        catalogue_issue = ""
        with closing(sqlite3.connect(self.work / CATALOG_CACHE, timeout=30, isolation_level=None)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS cards(shop,url,stamp,payload,error,PRIMARY KEY(shop,url))")
            checked = dict(db.execute("SELECT url,error FROM cards WHERE shop=? AND stamp>=?", (shop, started)))
            unavailable = sum(checked.get(url) == DELISTED for url in urls)
            updated = len(urls & checked.keys()) - unavailable

            def refresh(url, *, retry=False):
                try:
                    rows = active_cards(self.work, client, shop, url)
                except CardRemoved:
                    rows, status = [], DELISTED
                except CARD_ERRORS as error:
                    if isinstance(error, HTTPError) and error.code in (403, 429, 503):
                        raise
                    label = self.card_issue(error)
                    can_retry = not retry and isinstance(error, (ValueError, etree.LxmlError))
                    if not can_retry:
                        logger.warning("%s: %s — %s", shop, url, error)
                    failures[url] = (label, can_retry)
                    return None
                else:
                    status = ""
                failures.pop(url, None)
                db.execute("INSERT OR REPLACE INTO cards VALUES(?,?,?,?,?)",
                           (shop, url, checked_at(), json.dumps(rows, ensure_ascii=False), status))
                return status

            try:
                for url in sorted(urls - checked.keys()):
                    outcome = refresh(url)
                    updated += outcome == ""
                    unavailable += outcome == DELISTED
                for url, (_, can_retry) in list(failures.items()):
                    if not can_retry:
                        continue
                    outcome = refresh(url, retry=True)
                    updated += outcome == ""
                    unavailable += outcome == DELISTED
            except CARD_ERRORS as error:
                catalogue_issue = self.card_issue(error)
                logger.warning("%s: сбор прерван — %s", shop, error)
        detail = f"Обновлено {updated} из {len(urls)} карточек"
        if unavailable:
            detail += f". Снято с витрины: {unavailable}"
        if failures:
            issues = Counter(label for label, _ in failures.values())
            detail += ". Ошибки: " + ", ".join(f"{label} — {count}" for label, count in issues.most_common())
        if catalogue_issue:
            detail += f". Сбор прерван: {catalogue_issue}"
        return not failures and not catalogue_issue and updated + unavailable == len(urls), detail

    @staticmethod
    def card_issue(error):
        if isinstance(error, HTTPError):
            return f"HTTP {error.code}"
        if isinstance(error, OSError):
            return "Сайт не ответил"
        if isinstance(error, ValueError):
            return str(error) or "Карточка изменила формат"
        return "Страница изменила формат"
