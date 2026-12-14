"""Incremental catalogue discovery, independent of linked-card price updates."""
import json
import logging
import sqlite3
import time
from contextlib import closing
from threading import Event, Lock, Thread
from urllib.error import HTTPError

from catalog_parser import (DELISTED, HOSTS, SHOPS, CardRemoved, Client, CollectionInProgress,
                            collection_lock, product_urls)
from daily_prices import CATALOG_CACHE, active_cards
from price_watch import checked_at


log = logging.getLogger(__name__)
INTERVALS = {"directshop": 1, "arondite": 1, "greenprice": 2, "starlinecomp": 2,
             "forcecom": 6, "sulpak": 6, "whitewind": 6}


class DiscoveryClient(Client):
    """One rate limiter and one HTTP request at a time per store. Prices take priority."""
    def __init__(self, daily, shop):
        super().__init__(HOSTS[shop], delay=1.0 if shop in {"greenprice","forcecom","sulpak"} else 1.5)
        self.modified = {}
        self.daily, self.shop = daily, shop
        self.guard = Lock()
        self.blocked_until = 0

    def get(self, *args, **kwargs):
        while True:
            with self.guard:
                if not self.daily.refreshing[self.shop].is_set() and time.time() >= self.blocked_until:
                    try:
                        with collection_lock(self.daily.work, self.shop):
                            return super().get(*args, **kwargs)
                    except CollectionInProgress:
                        pass
                    except HTTPError as error:
                        if error.code in (403, 429, 503):
                            retry = error.headers.get("Retry-After", "")
                            self.blocked_until = time.time() + max(1800, int(retry) if retry.isdigit() else 0)
                        raise
            time.sleep(10)


class CatalogDiscovery:
    def __init__(self, daily):
        self.daily = daily
        self.path = daily.work / CATALOG_CACHE
        self.clients = {}
        self.ready = {shop: Event() for shop in SHOPS}

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    def start(self):
        if self.clients or self.daily.enabled_time()[0] is None:
            return
        with closing(self.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS cards(shop,url,stamp,payload,error,PRIMARY KEY(shop,url));
                CREATE TABLE IF NOT EXISTS discovery (
                    shop TEXT PRIMARY KEY, scanned INTEGER DEFAULT 0, finished TEXT DEFAULT '',
                    due REAL DEFAULT 0, issue TEXT DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS pending_cards (
                    shop TEXT, url TEXT, retry REAL DEFAULT 0, attempts INTEGER DEFAULT 0,
                    issue TEXT DEFAULT '', PRIMARY KEY(shop,url)
                );
                CREATE INDEX IF NOT EXISTS pending_retry ON pending_cards(shop,retry);
                CREATE TABLE IF NOT EXISTS additions (
                    shop TEXT, url TEXT, added REAL, PRIMARY KEY(shop,url)
                );
                CREATE INDEX IF NOT EXISTS added_time ON additions(shop,added);
            """)
            if "recheck" not in {r[1] for r in db.execute("PRAGMA table_info(pending_cards)")}:
                db.execute("ALTER TABLE pending_cards ADD COLUMN recheck INTEGER DEFAULT 0")
            db.execute("CREATE INDEX IF NOT EXISTS pending_failed ON pending_cards(shop,retry) WHERE attempts>0")
            with db:
                db.executemany("INSERT OR IGNORE INTO discovery(shop) VALUES (?)", [(s,) for s in SHOPS])
        for shop in SHOPS:
            self.clients[shop] = DiscoveryClient(self.daily, shop)
            for action in (self.scan, self.download):
                Thread(target=self.worker, args=(shop, action), daemon=True,
                       name=f"catalog-{action.__name__}-{shop}").start()

    def worker(self, shop, action):
        while True:
            try:
                with closing(self.connect()) as db:
                    delay = action(db, shop)
            except Exception:
                log.exception("Discovery %s failed for %s", action.__name__, shop)
                delay = 60
            if delay:
                if action == self.download:
                    self.ready[shop].wait(delay)
                    self.ready[shop].clear()
                else:
                    time.sleep(delay)

    def scan(self, db, shop):
        due, = db.execute("SELECT due FROM discovery WHERE shop=?", (shop,)).fetchone()
        if due > time.time():
            return due - time.time()
        self.clients[shop].modified.clear()
        stale = set()
        known = self.daily.discovery_cache(shop, checked_at(), stale)
        pending = {url for url, in db.execute("SELECT url FROM pending_cards WHERE shop=?", (shop,))}
        with db:
            db.executemany("DELETE FROM pending_cards WHERE shop=? AND url=?",
                           [(shop, url) for url in (pending & known) - stale])
            db.execute("UPDATE discovery SET scanned=0,issue='',due=0 WHERE shop=?", (shop,))
        known.update(pending)
        batch, priorities, count = [], [], 0
        last_flush = time.monotonic()

        def flush():
            with db:
                db.executemany("INSERT OR IGNORE INTO pending_cards(shop,url,recheck,retry) VALUES (?,?,?,?)", batch)
                db.executemany("UPDATE pending_cards SET retry=? WHERE shop=? AND url=? AND attempts=0 AND recheck=0 AND retry<>?",priorities)
                priorities.clear()
                db.execute("UPDATE discovery SET scanned=? WHERE shop=?", (count, shop))
            if batch:
                self.ready[shop].set()
                batch.clear()

        try:
            for url in product_urls(self.clients[shop], shop):
                count += 1
                modified = self.clients[shop].modified.get(url,0)
                if modified and url in pending:
                    priorities.append((-modified,shop,url,-modified))
                if url not in known or (url in stale and url not in pending):
                    known.add(url)
                    again = int(url in stale)
                    batch.append((shop, url, again, 1 if again else -modified))
                if count % 50 == 0 or count == 1 or time.monotonic() - last_flush > 10:
                    flush()
                    last_flush = time.monotonic()
        except Exception as error:
            flush()
            log.warning("Index %s: %s", shop, error)
            with db:
                db.execute("UPDATE discovery SET issue=?,due=? WHERE shop=?",
                           (self.daily.card_issue(error), time.time() + 1800, shop))
            return 1800
        flush()
        delay = INTERVALS[shop] * 3600
        with db:
            db.execute("UPDATE discovery SET finished=?,due=? WHERE shop=?",
                       (checked_at(), time.time() + delay, shop))
        return delay

    def download(self, db, shop):
        # Due retries cannot wait behind tens of thousands of new URLs.
        item = db.execute("""SELECT url,attempts,recheck FROM pending_cards WHERE shop=? AND attempts>0
                             AND retry<=? ORDER BY retry,rowid LIMIT 1""",(shop,time.time())).fetchone()
        if not item:
            # Allow stale cards to advance during long first-time imports.
            # One in ten successful visits is reserved for their queue.
            if getattr(self.clients[shop], "since_review", 0) >= 9:
                item = db.execute("SELECT url,attempts,recheck FROM pending_cards WHERE shop=? AND retry=1 AND recheck=1 LIMIT 1",(shop,)).fetchone()
                self.clients[shop].since_review = 0
        if not item:
            item = db.execute("""SELECT url,attempts,recheck FROM pending_cards WHERE shop=? AND retry<=?
                             ORDER BY retry,rowid LIMIT 1""", (shop, time.time())).fetchone()
        if not item:
            return 60
        url, attempts, recheck = item
        client = self.clients[shop]
        client.since_review = 0 if recheck else getattr(client, "since_review", 0) + 1
        if recheck:
            # A daily price refresh may have overtaken this queued visit.
            recent = db.execute("""SELECT 1 FROM cards WHERE shop=? AND url=?
                    AND julianday(stamp)>julianday('now','-1 day')""",(shop,url)).fetchone()
            if recent:
                with db:
                    db.execute("DELETE FROM pending_cards WHERE shop=? AND url=?",(shop,url))
                return 0
        try:
            rows = active_cards(self.daily.work, self.clients[shop], shop, url)
        except CardRemoved:
            # Remember the URL only. The next day's discovery may see it back in stock.
            with db:
                if db.execute("DELETE FROM pending_cards WHERE shop=? AND url=?", (shop, url)).rowcount:
                    db.execute("INSERT OR REPLACE INTO cards VALUES(?,?,?,'[]',?)",
                               (shop, url, checked_at(), DELISTED))
            return 0
        except Exception as error:
            if not attempts:
                log.warning("New card %s: %s (%s)", shop, url, self.daily.card_issue(error))
            delay = min(86400, 1800 * 2**min(attempts, 6))
            with db:
                db.execute("""UPDATE pending_cards SET retry=?,attempts=attempts+1,issue=?
                              WHERE shop=? AND url=?""",
                           (time.time() + delay, self.daily.card_issue(error), shop, url))
            return 0
        with db:
            if db.execute("DELETE FROM pending_cards WHERE shop=? AND url=?", (shop, url)).rowcount:
                db.execute("INSERT OR REPLACE INTO cards VALUES(?,?,?,?, '')",
                           (shop, url, checked_at(), json.dumps(rows, ensure_ascii=False)))
                if recheck:
                    return 0
                db.execute("INSERT OR IGNORE INTO additions VALUES(?,?,?)", (shop, url, time.time()))
        return 0

    def snapshot(self):
        if not self.clients:
            return []
        with closing(self.connect()) as db:
            now = time.time()
            result = []
            for shop, scanned, finished, due, issue in db.execute("SELECT * FROM discovery ORDER BY shop"):
                pending, failed, repeats = db.execute(
                    "SELECT count(*),count(nullif(issue,'')),coalesce(sum(recheck),0) FROM pending_cards WHERE shop=?", (shop,)).fetchone()
                added, = db.execute("SELECT count(*) FROM additions WHERE shop=? AND added>=?",
                                    (shop, now - 86400)).fetchone()
                if self.daily.refreshing[shop].is_set():
                    phase = "Обновление цен"
                elif self.clients[shop].blocked_until > now:
                    phase = "Пауза по ответу сайта"
                elif issue:
                    phase = "Повтор обхода"
                elif not due:
                    phase = "Поиск ссылок"
                else:
                    phase = "Загрузка" if pending > failed else "Ожидание"
                result.append(dict(name=SHOPS[shop], phase=phase, scanned=scanned, finished=finished,
                                   due=due, issue=issue, pending=pending, new_pending=pending-repeats, repeats=repeats, failed=failed, added=added))
            return result
