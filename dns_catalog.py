"""Connect the standalone DNS Almaty collector and its completed exports."""

import csv
import io
import os
import re
import subprocess
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile

from article_match import brand, distinctive, code, is_cartridge, is_chip, is_smartphone, norm
from dns_watch import TARGETS


HOST = "https://www.dns-shop.kz"
ARCHIVE_NAME = re.compile(r"DNS-Almaty-(\d{4}-\d{2}-\d{2})-(06|18)\.zip")
UID = re.compile(r"[a-f0-9]{16}")
PRICE = re.compile(r"[1-9]\d{0,9}")
COUNT = re.compile(r"0|[1-9]\d{0,9}")
ARTICLE_TOKEN = re.compile(r"[\w]+(?:[./#+_-][\w]+)*")
MAX_ARCHIVE_BYTES = 32 * 1024 * 1024
AUDIT_URL = re.compile(re.escape(HOST) + r"/catalog/(?:recipe/)?[a-f0-9]{16}/[a-z0-9_-]+/")


def archive_slot(name):
    match = ARCHIVE_NAME.fullmatch(name)
    if not match:
        raise ValueError("Выберите готовый архив DNS-Almaty-ГГГГ-ММ-ДД-06.zip или -18.zip.")
    day, hour = match.groups()
    date.fromisoformat(day)
    return day, hour


def read_export(path):
    def rows(zip_file, name):
        entry = zip_file.getinfo(name)
        if entry.file_size > MAX_ARCHIVE_BYTES:
            raise ValueError("Файл CSV в архиве DNS слишком большой.")
        with zip_file.open(entry) as stream, io.TextIOWrapper(stream, encoding="utf-8-sig", newline="") as text:
            yield from csv.DictReader(text, delimiter=";")

    products, sections = {}, set()
    total_prices = total_unpriced = 0
    with ZipFile(path) as archive:
        for row in rows(archive, "Проверка.csv"):
            url, expected, valid = (row.get(key) or "" for key in ("url", "dns_count", "valid_prices"))
            unpriced = row.get("without_price", "0") or ""
            if (not AUDIT_URL.fullmatch(url) or "/markdown/" in url or url in sections
                    or not PRICE.fullmatch(expected) or not COUNT.fullmatch(valid) or not COUNT.fullmatch(unpriced)
                    or int(expected) != int(valid) + int(unpriced)):
                raise ValueError("В архиве DNS не сошлась проверка разделов.")
            sections.add(url)
            total_prices += int(valid)
            total_unpriced += int(unpriced)
        for row in rows(archive, "Алматы.csv"):
            uid, name, amount, city, checked = (row.get(key) or "" for key in ("uid", "name", "price_kzt", "city", "date"))
            if not (UID.fullmatch(uid) and name.strip() and (not amount or PRICE.fullmatch(amount))
                    and city == "Алматы") or uid in products:
                raise ValueError("В архиве DNS есть некорректные или повторяющиеся карточки.")
            url = row.get("url") or ""
            if url and not re.fullmatch(re.escape(f"{HOST}/product/{uid}/") + r"[a-z0-9_-]+/", url):
                raise ValueError("В архиве DNS есть ссылка, не соответствующая UID.")
            products[uid] = (name, int(amount) if amount else None, date.fromisoformat(checked).isoformat(), url, row.get("in_stock") == "yes")
    priced = sum(amount is not None for _, amount, _, _, _ in products.values())
    if not 40_000 <= priced <= total_prices or len(products) - priced > total_unpriced or len(sections) < 900:
        raise ValueError("В архиве DNS недостаточно товаров или проверенных разделов.")
    return products


class DnsCatalog:
    def __init__(self, work, index, script):
        self.work = work / "dns-stock"
        self.output = self.work / "outputs"
        external = os.environ.get("OVER_DNS_OUTPUTS")
        self.folders = (self.output, Path(external).resolve()) if external else (self.output,)
        self.folders += (work / "dns-catalog" / "outputs",)
        executable = os.environ.get("OVER_DNS_ELECTRON")
        bundled = work / "dns-electron" / "electron.exe"
        installed = script.parent / "node_modules" / "electron" / "dist" / "electron.exe"
        self.executable = Path(executable) if executable else bundled if bundled.is_file() else installed
        self.script = script
        self.index = index
        self.previous = {}
        self.current = None
        self.process = None
        self.issue = ""
        self.known_uids = {}
        for target in TARGETS.values():
            exact, titles = index.lookup(target.article)
            candidates = exact or titles
            if len(candidates) == 1:
                self.known_uids[target.url.split("/")[4]] = (next(iter(candidates)), target.url)

    def can_run(self):
        return os.name == "nt" and self.executable.is_file() and self.script.is_file()

    def collecting(self):
        if self.process is not None:
            return self.process.poll() is None
        # A standalone worker may survive an application restart.
        log = self.work / "parser.log"
        if not log.exists():
            return False
        import time
        if time.time() - log.stat().st_mtime > 600:
            return False
        with log.open("rb") as stream:
            stream.seek(max(0,log.stat().st_size-4096))
            tail = stream.read().decode("utf-8","replace").splitlines()
        return bool(tail and not any(x in tail[-1] for x in (" DONE ", " FAILED ", "Already exported")))

    def run(self):
        if self.collecting():
            return
        if not self.can_run():
            raise ValueError("Установите Electron для запуска DNS-парсера или импортируйте готовый ZIP.")
        self.work.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, OVER_DNS_WORK=str(self.work.resolve()))
        env.pop("P1_API_TOKEN", None)
        env.pop("P1_PRICING_API_TOKEN", None)
        env.pop("DNS_SLOT", None)
        try:
            with (self.work / "parser.log").open("ab") as log:
                self.process = subprocess.Popen([str(self.executable.resolve()), str(self.script.resolve())],
                    env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            raise ValueError("Не удалось запустить DNS-парсер.") from None

    def import_archive(self, name, contents):
        archive_slot(name)
        self.output.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=self.output, delete=False, suffix=".tmp") as file:
            pending = Path(file.name)
            file.write(contents)
        try:
            self.validate(pending)
            pending.replace(self.output / name)
        finally:
            pending.unlink(missing_ok=True)

    def validate(self, path):
        try:
            return read_export(path)
        except (BadZipFile, KeyError, UnicodeError, csv.Error, RuntimeError, OSError):
            raise ValueError("В ZIP не удалось прочитать полную выгрузку DNS и файл проверки.") from None

    def match(self, uid, name):
        if uid in self.known_uids:
            return self.known_uids[uid]
        item = {"name": name}
        if is_cartridge(item) or is_chip(item) or is_smartphone(item):
            return "", ""
        title = norm(name)
        matches = set()
        for article in ARTICLE_TOKEN.findall(title):
            candidates = self.index.literal.get(article)
            if not candidates or not distinctive(code(article)):
                continue
            for sku in candidates:
                target = self.index.catalog[sku]
                maker = norm(target.get("brand"))
                if (not maker or not re.search(r"(?<!\w)" + re.escape(maker) + r"(?!\w)", title)
                        or is_cartridge(target) or is_smartphone(target) or is_chip(target)):
                    continue
                result = self.index.compare(dict(item, article=article, brand=brand(maker)))
                if result.get("over_sku") == sku:
                    matches.add(sku)
        return (next(iter(matches)), "") if len(matches) == 1 else ("", "")

    def scan(self):
        files = []
        for folder in self.folders:
            for path in folder.glob("DNS-Almaty-*.zip"):
                try:
                    day, hour = archive_slot(path.name)
                    stamp = path.stat()
                except (ValueError, OSError):
                    continue
                files.append(((day, hour, stamp.st_mtime_ns), path, stamp.st_size))
        files.sort(reverse=True)
        self.issue = ""
        for stamp, path, size in files:
            key = (path, stamp, size)
            if key == self.current:
                return
            if key in self.previous:
                self.issue = self.previous[key]
                continue
            try:
                if size > MAX_ARCHIVE_BYTES:
                    raise ValueError("Архив DNS слишком большой.")
                products = self.validate(path)
            except ValueError as error:
                self.previous[key] = self.issue = str(error)
                continue
            matches = {}
            for uid, (name, amount, checked, url, available) in products.items():
                sku, default_url = self.match(uid, name)
                if sku:
                    matches[uid] = (sku, amount, checked, url or default_url, available)
            self.current = key
            self.available = sum(v[4] and bool(v[1]) for v in products.values())
            self.available_linked = sum(v[4] and bool(v[1]) for v in matches.values())
            self.linked = matches
            self.products = len(products)
            self.without_price = sum(amount is None for _, amount, _, _, _ in products.values())
            self.linked_prices = sum(amount is not None for _, amount, _, _, _ in matches.values())
            return

    def status(self):
        self.scan()
        return dict(can_run=self.can_run(), running=self.collecting(),
                    exit=self.process.poll() if self.process is not None else None,
                    date=self.current[1][0] if self.current else "", hour=self.current[1][1] if self.current else "",
                    products=self.products if self.current else 0, linked=len(self.linked) if self.current else 0,
                    without_price=self.without_price if self.current else 0,
                    linked_prices=self.linked_prices if self.current else 0,
                    available=getattr(self,"available",0), available_linked=getattr(self,"available_linked",0), error=self.issue)

    def offers(self):
        self.scan()
        if self.current:
            for sku, amount, checked, url, available in self.linked.values():
                if available and amount is not None:
                    yield sku, "almaty", dict(price=Decimal(amount), cash=Decimal(amount), checked=checked,
                                             url=url, seller="DNS", catalog_only=False)
