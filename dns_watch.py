"""Import verified price observations from rendered DNS Almaty cards."""

import argparse
import json
import logging
import os
import secrets
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from catalog_parser import price
from price_watch import Target, checked_at, record_round


PRODUCTS = (
    ("1663778", "A520M-HVS", "Материнская плата ASRock A520M-HVS", "Материнские платы",
     "55c6dee19c061b80/materinskaa-plata-asrock-a520m-hvs/"),
    ("5499607", "SNV3S/1000G", "SSD Kingston NV3 1 ТБ", "Твердотельные диски (SSD)",
     "fe0d78e690d9d582/1000-gb-m2-nvme-nakopitel-kingston-nv3-snv3s1000g/"),
    ("1047141", "910-004642", "Мышь Logitech M170 Grey", "Мыши",
     "a65b246bde7b3330/mys-besprovodnaa-logitech-m170-910-004642-seryj/"),
    ("1664985", "910-005823", "Мышь Logitech G102 Lightsync Black", "Мыши",
     "9cfc68c99fcd3332/mys-provodnaa-logitech-g102-lightsync-910-005823-cernyj/"),
    ("5054905", "910-005824", "Мышь Logitech G102 Lightsync White", "Мыши",
     "1bdb5da8fda6ed20/mys-provodnaa-logitech-g102-lightsync-910-005824-belyj/"),
)
TARGETS = {code: Target("dns", "https://www.dns-shop.kz/product/" + path, "shop_sku", code,
                        article, name, group, "", "") for code, article, name, group, path in PRODUCTS}


def launch_dns_browser(work):
    if sys.platform != "win32":
        return
    paths = [Path(base) / "Microsoft/Edge/Application/msedge.exe"
             for key in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA") if (base := os.getenv(key))]
    edge = next((path for path in paths if path.is_file()), None)
    if edge is None:
        return
    extension = Path(__file__).resolve().parent / "dns_extension"
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    try:
        subprocess.Popen([str(edge), f"--user-data-dir={(work / 'dns-browser').resolve()}",
                          f"--load-extension={extension}", "--no-first-run", "--no-default-browser-check",
                          "--start-minimized", "about:blank"], startupinfo=startup,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        logging.exception("Could not open the dedicated DNS browser")


def watch_enabled(db):
    settings = dict(db.execute("SELECT key, value FROM settings WHERE key IN ('enabled', 'dns_enabled')"))
    return settings.get("enabled") == "1" and settings.get("dns_enabled", "1") == "1"


def import_browser_round(db, results, *, extension=False):
    by_code = {str(row["code"]): row for row in results}
    if len(results) != len(TARGETS) or by_code.keys() != TARGETS.keys():
        raise ValueError("Нужен результат для каждой контрольной карточки DNS.")
    db.execute("BEGIN IMMEDIATE")
    if not watch_enabled(db):
        db.rollback()
        return {"paused": True}
    db.executemany("""INSERT OR IGNORE INTO targets
                   (shop,url,field,identifier,article,name,category,amount,checked)
                   VALUES (:shop,:url,:field,:identifier,:article,:name,:category,:amount,:checked)""",
                   [vars(target) for target in TARGETS.values()])
    stored = {row["identifier"]: Target(**dict(row)) for row in db.execute("SELECT * FROM targets WHERE shop='dns'")}
    targets = [stored[code] for code in TARGETS]
    observed, failures = [], []
    unavailable = 0
    stamp = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    for target in targets:
        row = by_code[target.identifier]
        if row.get("error"):
            failures.append(str(row["error"])[:180])
            continue
        amount = price(row.get("price"))
        article = str(row.get("article", "")).casefold()
        if row.get("city") != "almaty" or row.get("url") != target.url or article != target.article.casefold():
            failures.append("Не подтверждены Алматы или артикул карточки DNS")
            continue
        if row.get("unavailable") is True:
            unavailable += 1
        elif amount:
            observed.append((target, amount, checked_at()))
        else:
            failures.append("Цена на витрине DNS Алматы не подтверждена")
    if extension:
        db.execute("INSERT OR REPLACE INTO settings VALUES ('dns_extension_round', ?)", (stamp,))
    changed = record_round(db, "dns", targets, observed, failures, stamp, unavailable=unavailable)
    return {"prices": len(observed), "unavailable": unavailable, "tracked": len(targets),
            "changed": changed, "errors": failures}


class DnsBrowser:
    INTERVAL = 15 * 60
    LEASE = 4 * 60

    def __init__(self, watch):
        self.watch = watch
        self.last_seen = ""
        self.lease = None
        self.requested = False

    def status(self):
        with closing(self.watch.connect()) as db:
            paused = not watch_enabled(db)
            row = db.execute("SELECT value FROM settings WHERE key='dns_extension_round'").fetchone()
        return {"paused": paused, "last_seen": self.last_seen, "last_round": row[0] if row else ""}

    def claim(self):
        self.last_seen = checked_at()
        now = time.time()
        with closing(self.watch.connect()) as db:
            if not watch_enabled(db):
                return {"state": "paused"}
            saved = db.execute("SELECT value FROM settings WHERE key='dns_extension_round'").fetchone()
        if self.lease and self.lease[1] > now:
            return {"state": "busy"}
        if saved and not self.requested and now - datetime.fromisoformat(saved[0]).timestamp() < self.INTERVAL:
            return {"state": "waiting"}
        self.lease = (secrets.token_urlsafe(24), now + self.LEASE)
        return {"state": "ready", "job": self.lease[0], "targets": [
            {"code": code, "article": target.article, "url": target.url} for code, target in TARGETS.items()
        ]}

    def complete(self, job, results):
        if not self.lease or job != self.lease[0] or time.time() > self.lease[1]:
            raise ValueError("Запуск DNS завершился или устарел.")
        with closing(self.watch.connect()) as db:
            saved = import_browser_round(db, results, extension=True)
        self.lease = None
        self.requested = False
        self.last_seen = checked_at()
        return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=Path("work"))
    parser.add_argument("--targets", action="store_true", help="Print the watch state and approved public card URLs.")
    args = parser.parse_args()
    database = (args.work / "price-watch.sqlite").resolve().as_uri()
    with closing(sqlite3.connect(database + "?mode=rw", timeout=15, uri=True)) as db:
        db.row_factory = sqlite3.Row
        if args.targets:
            result = {"enabled": watch_enabled(db), "targets": [
                {"code": code, "article": target.article, "url": target.url} for code, target in TARGETS.items()
            ]}
        else:
            result = import_browser_round(db, json.load(sys.stdin))
        print(json.dumps(result))


if __name__ == "__main__":
    main()
