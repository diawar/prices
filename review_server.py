"""Local manual matching desk. Start with: python review_server.py"""
import argparse
import csv
import hashlib
import io
import json
import math
import re
import sqlite3
import time
from zipfile import ZIP_DEFLATED, ZipFile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import RLock
from itertools import chain
from pathlib import Path
from string import Template
from urllib.parse import parse_qs, unquote, urlsplit

from article_match import ArticleIndex, code, is_board_shop_code
from catalog_parser import DELISTED, FIELDS, HOSTS, SHOPS
from catalog_discovery import CatalogDiscovery
from category_prices import category_scope, online_offers, render_categories, seller_offers
from daily_prices import CATALOG_CACHES, DailyPrices, sellable
from dns_catalog import DnsCatalog, MAX_ARCHIVE_BYTES
from dns_watch import DnsBrowser, launch_dns_browser
from kaspi_prices import CITY_IDS, kaspi_coverage, kaspi_offers, refresh as refresh_kaspi
from p1_club_prices import SNAPSHOT, load_snapshot, load_club_prices, load_kaspi_catalog, p1_snapshot_status
from p1_special_prices import load_special_prices
from price_watch import PriceWatch, select_targets
from regional_prices import regional_offers, render_prices
from whitewind_stock import STOCK_FIELDS, StockChecks, read_stock, stock_columns

ROOT = Path(__file__).resolve().parent
DNS_BROWSER_ORIGIN = "chrome-extension://eibgnohjecobhdfjgihjeiimkoajobaj"
DNS_BROWSER_ROUTES = {"/api/dns-browser/claim", "/api/dns-browser/complete"}
STATUSES = ("pending", "manual", "auto", "absent", "error")
SIZE = 35


def app_page(body, section):
    header = Template((ROOT / "review_ui" / "header.html").read_text(encoding="utf-8"))
    current = {f"{name}_current": ' aria-current="page"' if name == section else ""
               for name in ("prices", "categories", "matching", "updates", "recommendations")}
    return body.replace(b"<!-- site-header -->", header.substitute(current).encode("utf-8"), 1)


def tokens(value):
    return set(re.findall(r"[a-zа-яё0-9]+", value.casefold()))


def compact(value):
    return re.sub(r"[^a-zа-яё0-9]", "", value.casefold())


class Desk:
    def __init__(self, catalog, storage, initial):
        work = storage.resolve().parent
        self.cache_paths = [work / name for name in CATALOG_CACHES]
        self.daily_prices = DailyPrices(work)
        self.discovery = CatalogDiscovery(self.daily_prices)
        self.whitewind_stock = StockChecks(self.cache_paths[1])
        self.price_watch = PriceWatch(storage.resolve().parent)
        self.dns_browser = DnsBrowser(self.price_watch)
        self.kaspi_refresh_pool = ThreadPoolExecutor(max_workers=1)
        self.kaspi_refresh = None
        self.base_catalog = json.loads(catalog.read_text(encoding="utf-8-sig"))
        self.p1_path = work / SNAPSHOT
        self.index_catalog()
        self.db = sqlite3.connect(storage, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS dataset(id INTEGER PRIMARY KEY, filename TEXT, content TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS decisions(id TEXT PRIMARY KEY, action TEXT, sku TEXT, version INTEGER)")
        saved = self.db.execute("SELECT filename,content FROM dataset WHERE id=1").fetchone()
        if saved:
            self.replace(*saved, persist=False)
        else:
            self.replace(initial.name, initial.read_text(encoding="utf-8-sig"))

    def index_catalog(self):
        work = self.p1_path.parent
        self.report = self.report_job = None
        self.p1_version = self.p1_path.stat().st_mtime_ns if self.p1_path.exists() else 0
        data = load_snapshot(work)
        self.bonuses = data.get("prices",{})
        self.catalog = dict(self.base_catalog)
        if data.get("products"):
            self.catalog = {k: {**self.base_catalog.get(k,{}), **{f:v for f,v in item.items() if v}}
                            for k,item in data["products"].items()}
        else:
            self.catalog.update(data.get("kaspi_products",{}))
        previous = getattr(self,"dns_catalog",None)
        self.articles = ArticleIndex(self.catalog)
        self.dns_catalog = DnsCatalog(work, self.articles, ROOT / "dns_parsing" / "main.cjs")
        self.words = defaultdict(set)
        self.codes = defaultdict(set)
        for sku, item in self.catalog.items():
            article = item.get("article") or ""
            self.codes[compact(article)].add(sku)
            for word in tokens(" ".join([sku, article, item.get("name") or "", item.get("brand") or ""])):
                self.words[word].add(sku)
        if previous:
            self.dns_catalog.process = previous.process

    def prepare(self, r):
        signature = [r["shop"], r["url"], r.get("variant_id", ""), r["article"].casefold() or r["name"].casefold()]
        key = hashlib.sha256(json.dumps(signature, ensure_ascii=False).encode()).hexdigest()
        if not r.get("error"):
            r.update({"over_sku":"","over_url":"","candidate_skus":"",**self.articles.compare(r)})
        linked = self.catalog.get(r["over_sku"], {})
        category = r.get("category") or linked.get("category")
        if not category:
            name = r["name"].casefold()
            category = next((c for prefix,c in [("принтер","Принтеры"),("мфу","МФУ"),("картридж","Картриджи"),("мышь","Мыши"),("клавиатура","Клавиатуры")] if name.startswith(prefix)), "Без категории")
        return key, dict(r, id=key, group=category)

    def replace(self, filename, content, persist=True):
        reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")), delimiter=";")
        required = {"shop", "url", "name", "article", "match", "over_sku"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("Нужен CSV парсера каталогов с разделителем «;».")
        rows = {}
        for line, r in enumerate(reader, 2):
            if None in r or any(v is None for v in r.values()):
                raise ValueError(f"Неверное число полей в строке {line}.")
            if r["shop"] not in SHOPS or not r["url"].startswith("https://" + HOSTS[r["shop"]] + "/"):
                raise ValueError(f"Неизвестный магазин или ссылка в строке {line}.")
            key, row = self.prepare(r)
            if key in rows:
                raise ValueError(f"Карточка повторяется в строке {line}. Проверьте выгрузку.")
            rows[key] = row
        if not rows:
            raise ValueError("В выгрузке нет товарных строк.")
        if persist:
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO dataset VALUES(1,?,?)", (filename, content))
        self.rows, self.filename, self.fields = rows, filename, reader.fieldnames
        self.decisions = {k:(a,s,v) for k,a,s,v in self.db.execute("SELECT * FROM decisions")}

        self.cache_offsets = {}
        self.url_stamps = {}
        self.removed_urls = set()
        self.last_sync = 0
        self.loading = True
        self.last_match = ""
        self.last_poll = ""
        self.active = None
        self.report = self.report_job = None
        self.url_keys = defaultdict(set)
        for key, row in rows.items():
            self.url_keys[row["shop"], row["url"]].add(key)

    def retain_decision(self, key, row, prior_keys):
        if key in self.decisions or not row.get("shop_sku"):
            return
        identity = (row.get("shop_sku"), row.get("variant_id"), row["name"].casefold())
        decisions = [self.decisions[old] for old in prior_keys if old in self.decisions
                     and (self.rows[old].get("shop_sku"), self.rows[old].get("variant_id"),
                          self.rows[old]["name"].casefold()) == identity]
        if len(decisions) == 1:
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO decisions VALUES(?,?,?,?)", (key, *decisions[0]))
                self.decisions[key] = self.db.execute(
                    "SELECT action,sku,version FROM decisions WHERE id=?", (key,)).fetchone()

    def sync(self, limit=None):
        if self.p1_path.exists() and self.p1_version != self.p1_path.stat().st_mtime_ns:
            self.index_catalog()
            self.loading = True
            self.cache_offsets.clear()
            self.url_stamps.clear()
            for row in self.rows.values():
                row.update(over_sku="", over_url="", candidate_skus="")
        if self.filename not in ("Directshop-GreenPrice-пример.csv", "competitors.csv"):
            return
        now = time.monotonic()
        if not self.loading and now - self.last_sync < 15:
            return
        processed = 0
        self.active = None
        for path in self.cache_paths:
            if not path.is_file():
                continue
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as cache:
                for seq, shop, url, stamp, payload, error in cache.execute(
                    "SELECT rowid,* FROM cards WHERE rowid>? ORDER BY rowid", (self.cache_offsets.get(path, 0),)
                ):
                    if limit and processed >= limit:
                        self.loading = True
                        return
                    processed += 1
                    identity = shop, url
                    if (error in ("", DELISTED) and shop in SHOPS
                            and stamp >= self.url_stamps.get(identity, "")):
                        keys = set()
                        prior_keys = self.url_keys[identity]
                        for record in json.loads(payload):
                            raw = dict.fromkeys(FIELDS, "")
                            raw.update(record, shop=shop, url=url, checked_utc=stamp)
                            key, row = self.prepare(raw)
                            self.last_match = time.strftime("%H:%M:%S")
                            self.retain_decision(key, row, prior_keys)
                            self.rows[key] = row
                            keys.add(key)
                        for key in self.url_keys[identity] - keys:
                            self.rows.pop(key, None)
                        self.url_keys[identity] = keys
                        self.url_stamps[identity] = stamp
                        if error == DELISTED:
                            self.removed_urls.add(url)
                        else:
                            self.removed_urls.discard(url)
                    self.cache_offsets[path] = seq
        self.last_sync = time.monotonic()
        self.last_poll = time.strftime("%H:%M:%S")
        self.loading = False

    def active_rows(self):
        if self.active is None:
            stock = read_stock(self.whitewind_stock.cache)
            self.active = [r for r in self.rows.values() if sellable(r, stock)]
        return self.active

    def state(self, r):
        action, sku, version = self.decisions.get(r["id"], ("", "", 0))
        if action and not (action=="manual" and sku not in self.catalog):
            return action, sku, version
        if r.get("error"):
            return "error", "", version
        if r["over_sku"] in self.catalog:
            value = float(self.bonuses.get(r["over_sku"],0))
            from catalog_parser import price
            amount = float(price(r.get("price_kzt")) or 0)
            if value and amount and max(value,amount) > 2*min(value,amount):
                return "outlier", r["over_sku"], version
            return "auto", r["over_sku"], version
        return "pending", "", version

    def queue(self, params):
        self.sync(limit=2500)
        counts = Counter()
        groups = Counter()
        current = params.get("status", "pending")
        page = max(0, int(params.get("page", 0)))
        selected = []
        for r in self.active_rows():
            if params.get("shop") and r["shop"] != params["shop"]:
                continue
            groups[r["group"]] += 1
            if params.get("category") and r["group"] != params["category"]:
                continue
            if params.get("q") and params["q"].casefold() not in " ".join((r["name"],r["article"],r.get("shop_sku",""))).casefold():
                continue
            status, _, _ = self.state(r)
            counts[status] += 1
            if current == "all" and params.get("hide_reviewed") == "1" and status in ("manual","absent"):
                continue
            if current == "all" or current == status:
                selected.append(r)
        page = min(page, max(0,(len(selected)-1)//SIZE))
        items = [dict(id=r["id"],name=r["name"] or r["url"],shop=r["shop"],group=r["group"],article=r["article"],status=self.state(r)[0]) for r in selected[page*SIZE:(page+1)*SIZE]]
        progress = dict(loading=self.loading, checked=self.last_poll, matched=self.last_match)
        return dict(rows=items, counts=counts, groups=sorted(groups), total=len(selected), progress=progress,
                    page=page, size=SIZE, filename=self.filename, live=bool(self.cache_offsets), catalog_size=len(self.catalog))

    def item(self, sku):
        rec = self.catalog[sku]
        return dict(sku=sku, **{k:rec.get(k,"") for k in ("name","brand","article","category","url")})

    def suggestions(self, row, query):
        scores = Counter()
        suggested = {s.strip() for s in row.get("candidate_skus","").split(",")} & self.catalog.keys()
        term = query.strip()
        if term:
            fields, titles = self.articles.lookup(term)
            hits = (fields or titles) | self.articles.variant_candidates(term, row)
            if term in self.catalog:
                hits.add(term)
            if hits:
                query_code = code(term)
                return [self.item(s) for s in sorted(hits, key=lambda s: (s != term,
                    code(self.catalog[s].get("article")) != query_code, s))]
            for sku in self.codes.get(compact(term), ()):
                scores[sku] += 120
        else:
            for sku in suggested:
                scores[sku] += 80
            term = " ".join((row["article"], row["name"]))
            if compact(row["article"]):
                for sku in self.codes.get(compact(row["article"]), ()):
                    scores[sku] += 65
        n = len(self.catalog)
        words = tokens(term)
        for w in words:
            pool = self.words.get(w, ())
            weight = math.log1p(n / (len(pool) + 1)) * (2 if any(c.isdigit() for c in w) else 1)
            for sku in pool:
                scores[sku] += weight
        if query and not scores and len(term)>=3:
            needle = compact(term)
            if needle:
                for compact_article, ids in self.codes.items():
                    if needle in compact_article:
                        for sku in ids:
                            scores[sku] += 1
        if not query:
            for sku in scores:
                if row.get("brand") and self.catalog[sku].get("brand","").casefold()==row["brand"].casefold():
                    scores[sku] += 2
        return [self.item(s) for s in sorted(scores,key=lambda s:(-scores[s],s))[:24]]

    def detail(self, key):
        r = self.rows[key]
        status, sku, ver = self.state(r)
        if is_board_shop_code(r):
            r = dict(r, manufacturer_article="")
        if r["shop"] == "whitewind":
            snapshot = read_stock(self.whitewind_stock.cache, urlsplit(r["url"]).path)
            r = dict(r, **stock_columns(r, snapshot))
        level = ("Подтверждено вручную" if status=="manual" else "Проверить цену и комплектацию" if status=="outlier"
                 else "Высокая" if status=="auto" and "бренд" in r.get("match","") else "Средняя" if status=="auto" else "Требует проверки")
        r = dict(r,confidence=level,bonus=self.bonuses.get(sku,""))
        return dict(row=r,status=status,version=ver,linked=self.item(sku) if sku in self.catalog else None)

    def decide(self, data):
        r = self.rows[data["id"]]
        status, linked_sku, version = self.state(r)
        if data.get("version") != version:
            raise ValueError("Решение изменилось. Обновите страницу.")
        action, sku = data["action"], data.get("sku","")
        if action not in ("manual","absent","reset") or (action=="manual" and sku not in self.catalog) or r.get("error"):
            raise ValueError("Недопустимое сопоставление.")
        if action == "manual" and status == "auto" and sku == linked_sku:
            return
        value = ("" if action=="reset" else action,sku if action=="manual" else "",version+1)
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO decisions VALUES(?,?,?,?)",(r["id"],*value))
        self.decisions[r["id"]] = value
        self.report = self.report_job = None

    def export(self):
        self.sync()
        stream = io.StringIO()
        cols = list(dict.fromkeys(self.fields + [*STOCK_FIELDS,"review_status","final_over_sku","final_over_url"]))
        writer = csv.DictWriter(stream, cols, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        labels = dict(zip(STATUSES,["На проверке","Вручную","Автоматически","Нет в каталоге","Ошибка карточки"]))
        labels["outlier"]="Проверить цену"
        stock = read_stock(self.whitewind_stock.cache)
        for r in self.active_rows():
            status, sku, _ = self.state(r)
            rec = dict(r,review_status=labels[status],final_over_sku=sku,final_over_url=self.catalog.get(sku,{}).get("url",""))
            if r["shop"] == "whitewind":
                rec.update(stock_columns(r, stock))
            writer.writerow({k:("'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v) for k,v in rec.items()})
        return stream.getvalue().encode("utf-8-sig")

    def city_offers(self, stock, price_catalog, scope=None):
        work = self.whitewind_stock.cache.parent
        active = [r for r in self.active_rows() if self.state(r)[0] != "outlier"]
        hidden = {r["url"] for r in self.rows.values()} - {r["url"] for r in active}
        shops = regional_offers(self.catalog, active, self.state, stock, work, self.removed_urls | hidden)
        result = chain((row for row in shops if scope is None or row[1] == scope),
                     kaspi_offers(work, price_catalog, scope),
                     (row for row in self.dns_catalog.offers() if not row[2].get("catalog_only"))
                     if scope in (None, "almaty") else ())

        from category_prices import fresh
        def usable(sku, offer):
            if not fresh(offer["checked"]):
                return False
            current = float(self.bonuses.get(sku,0))
            amount = float(offer.get("price") or offer.get("cash") or 0)
            return amount>0 and (not current or max(current,amount)<=2*min(current,amount))
        return (row for row in result if usable(row[0],row[2]))

    def prices(self, params):
        self.sync()
        work = self.whitewind_stock.cache.parent
        links, extra_products = load_kaspi_catalog(work)
        catalog = extra_products | self.catalog
        stock = read_stock(self.whitewind_stock.cache)
        offers = seller_offers(((sku, city), offer) for sku, city, offer in self.city_offers(stock, catalog))
        template = Template((ROOT / "review_ui" / "prices.html").read_text(encoding="utf-8"))
        prices = load_club_prices(work)
        return render_prices(params, catalog, offers, prices, template, kaspi_coverage(work, links),
                             special_prices=load_special_prices(work)).encode("utf-8")

    def monitor_prices(self, action):
        if action in {"start", "check"} and not self.price_watch.has_sample():
            self.sync()
            self.price_watch.seed(select_targets(self.active_rows(), self.catalog, self.state))
        state = self.price_watch.command(action)
        if action in {"start", "check"}:
            self.dns_browser.requested = True
        return {**state, "dns_browser": self.dns_browser.status()}

    def updates_status(self):
        self.sync()
        counts = {shop: {"products": 0, "linked": 0} for shop in SHOPS}
        for row in self.active_rows():
            if not row.get("error"):
                info = counts[row["shop"]]
                info["products"] += 1
                status, sku, _ = self.state(row)
                info["linked"] += status in {"auto", "manual"} and sku in self.catalog
        work = self.whitewind_stock.cache.parent
        _, extra = load_kaspi_catalog(work)
        cards = len({sku for sku, _, quote in kaspi_offers(work, extra | self.catalog) if quote["cash"] > 0})
        counts["kaspi"] = dict(products=cards, linked=cards)
        dns = self.dns_catalog.status()
        dns["scheduled"] = self.daily_prices.dns_enabled()
        counts["dns"] = dict(products=dns["available"], linked=dns["available_linked"])
        return {**self.price_watch.snapshot(), "dns_browser": self.dns_browser.status(),
                "daily": self.daily_prices.snapshot(), "catalog_counts": counts, "dns_catalog": dns,
                "discovery": self.discovery.snapshot(),
                "p1": p1_snapshot_status(self.whitewind_stock.cache.parent)}

    def prices_by_category(self, params):
        self.sync()
        comparing_stores, scope, _ = category_scope(params)
        work = self.whitewind_stock.cache.parent
        _, extra_products = load_kaspi_catalog(work)
        catalog = extra_products | self.catalog
        stock = read_stock(self.whitewind_stock.cache)
        if scope == "online":
            quotes = online_offers(self.catalog, self.active_rows(), self.state, stock)
        else:
            quotes = ((sku, offer) for sku, _, offer in self.city_offers(stock, catalog, scope))
        offers = seller_offers((sku, offer) for sku, offer in quotes if offer["price"] is not None)
        template = Template((ROOT / "review_ui" / "price_categories.html").read_text(encoding="utf-8"))
        prices = {} if comparing_stores else load_club_prices(work)
        return render_categories(params, catalog, offers, template, prices).encode("utf-8")

    def refresh_kaspi_delivery(self, city):
        if city not in CITY_IDS:
            raise ValueError("Неизвестный город.")
        if self.kaspi_refresh is None or self.kaspi_refresh[1].done():
            job = self.kaspi_refresh_pool.submit(
                refresh_kaspi, self.whitewind_stock.cache.parent, self.catalog, (), (), (city,), 0,
                existing_sample=True, force=True,
            )
            self.kaspi_refresh = (city, job)
        return self.kaspi_refresh_status()

    def kaspi_refresh_status(self):
        if self.kaspi_refresh is None:
            return {"running": False}
        city, job = self.kaspi_refresh
        if not job.done():
            return {"city": city, "running": True}
        try:
            result = job.result()
        except (OSError, ValueError, sqlite3.Error):
            return {"city": city, "running": False, "error": "Обновление Kaspi не завершилось."}
        refreshed = sum(result.get(status, 0) for status in ("bonus", "no_bonus", "no_offer"))
        return {"city": city, "running": False, "refreshed": refreshed, "errors": sum(result.values()) - refreshed}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, value, mime="application/json; charset=utf-8", status=200):
        if not isinstance(value,bytes):
            value=json.dumps(value,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        if self.is_dns_browser_request():
            self.send_header("Access-Control-Allow-Origin", DNS_BROWSER_ORIGIN)
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")
        if mime.startswith("text/csv"):
            self.send_header("Content-Disposition",'attachment; filename="catalog-reviewed.csv"')
        if mime == "application/zip":
            self.send_header("Content-Disposition", 'attachment; filename="over-club-price-dns-extension.zip"')
        self.send_header("Content-Length",str(len(value)))
        self.end_headers()
        self.wfile.write(value)

    def is_dns_browser_request(self):
        return (urlsplit(self.path).path in DNS_BROWSER_ROUTES and self.headers.get("Origin") == DNS_BROWSER_ORIGIN
                and self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}")

    def do_OPTIONS(self):
        if not self.is_dns_browser_request():
            return self.reply({}, status=403)
        return self.reply(b"", status=204)

    def serve(self, post):
        host=self.headers.get("Host","")
        port=self.server.server_port
        if host not in (f"127.0.0.1:{port}",f"localhost:{port}") or (post and self.headers.get("Origin")!="http://"+host
                                                                    and not self.is_dns_browser_request()):
            return self.reply({"error":"Недопустимый источник"},status=403)
        path=urlsplit(self.path)
        q={k:v[0] for k,v in parse_qs(path.query).items()}
        desk=self.server.desk
        try:
            if post:
                size=int(self.headers.get("Content-Length","0"))
                if path.path in DNS_BROWSER_ROUTES:
                    if not self.is_dns_browser_request() or not 0 < size <= 16384:
                        return self.reply({}, status=403)
                    result = json.loads(self.rfile.read(size))
                    if path.path.endswith("/claim"):
                        return self.reply(desk.dns_browser.claim())
                    return self.reply(desk.dns_browser.complete(result["job"], result["results"]))
                if path.path == "/api/dns-catalog/import":
                    if not 0 < size <= MAX_ARCHIVE_BYTES:
                        raise ValueError("Недопустимый размер архива DNS.")
                    filename = Path(unquote(self.headers.get("X-Filename", ""))).name
                    desk.dns_catalog.import_archive(filename, self.rfile.read(size))
                    return self.reply(desk.updates_status())
                if not 0<size<=180_000_000:
                    raise ValueError("Недопустимый размер файла.")
                body=self.rfile.read(size).decode("utf-8-sig")
                if path.path=="/api/decision":
                    desk.decide(json.loads(body))
                elif path.path=="/api/import":
                    desk.replace(Path(unquote(self.headers.get("X-Filename","catalog.csv"))).name,body)
                elif path.path == "/api/kaspi-refresh":
                    return self.reply(desk.refresh_kaspi_delivery(json.loads(body)["city"]))
                elif path.path == "/api/price-watch":
                    desk.monitor_prices(json.loads(body)["action"])
                    return self.reply(desk.updates_status())
                elif path.path == "/api/dns-catalog/run":
                    desk.dns_catalog.run()
                    return self.reply(desk.updates_status())
                else:
                    return self.reply({},status=404)
                return self.reply({"ok":True})
            if path.path=="/api/queue":
                return self.reply(desk.queue(q))
            if path.path=="/api/detail":
                return self.reply(desk.detail(q["id"]))
            if path.path == "/api/whitewind-stock":
                row = desk.rows[q["id"]]
                if row["shop"] != "whitewind" or row.get("error"):
                    return self.reply({}, status=404)
                stock, checking = desk.whitewind_stock.poll(row, start=q.get("start") == "1")
                return self.reply(dict(stock=stock, checking=checking))
            if path.path == "/api/kaspi-refresh":
                return self.reply(desk.kaspi_refresh_status())
            if path.path == "/api/price-watch":
                return self.reply(desk.updates_status())
            if path.path == "/dns-extension.zip":
                data = io.BytesIO()
                with ZipFile(data, mode="w", compression=ZIP_DEFLATED) as archive:
                    for filename in ("manifest.json", "worker.js", "README.md"):
                        archive.write(ROOT / "dns_extension" / filename, f"dns_extension/{filename}")
                return self.reply(data.getvalue(), "application/zip")
            if path.path=="/api/search":
                return self.reply(desk.suggestions(desk.rows[q["id"]],q.get("q","")))
            if path.path=="/export.csv":
                return self.reply(desk.export(),"text/csv; charset=utf-8")
            if path.path == "/recommendations":
                from recommendations import render
                return self.reply(app_page(render(desk,q), "recommendations"),"text/html; charset=utf-8")
            if path.path == "/prices":
                return self.reply(app_page(desk.prices(q), "prices"), "text/html; charset=utf-8")
            if path.path == "/price-categories":
                return self.reply(app_page(desk.prices_by_category(q), "categories"), "text/html; charset=utf-8")
            if path.path == "/updates":
                page = (ROOT / "review_ui" / "updates.html").read_bytes()
                return self.reply(app_page(page, "updates"), "text/html; charset=utf-8")
            if path.path == "/":
                page = (ROOT / "review_ui" / "index.html").read_bytes()
                return self.reply(app_page(page, "matching"), "text/html; charset=utf-8")
            assets={"/app.js":("app.js","text/javascript"),
                    "/app.css":("app.css","text/css"), "/kaspi-refresh.js":("kaspi-refresh.js","text/javascript"),
                    "/updates.js":("updates.js","text/javascript")}
            if path.path in assets:
                file,mime=assets[path.path]
                return self.reply((ROOT/"review_ui"/file).read_bytes(),mime+"; charset=utf-8")
            return self.reply({},status=404)
        except (KeyError,TypeError,ValueError,csv.Error) as exc:
            return self.reply({"error":str(exc)},status=400)

    def do_GET(self):
        if urlsplit(self.path).path in {"/","/recommendations","/updates","/app.css","/app.js","/updates.js","/kaspi-refresh.js"}:
            return self.serve(False)
        with self.server.lock:
            self.serve(False)

    def do_POST(self):
        with self.server.lock:
            self.serve(True)


class ReviewHTTPServer(ThreadingHTTPServer):
    lock = RLock()
    request_queue_size = 64

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(15)
        return sock, address

    def service_actions(self):
        if not self.lock.acquire(blocking=False):
            return
        try:
            self.background()
        finally:
            self.lock.release()

    def background(self):
        try:
            self.desk.sync(limit=2500)
        except sqlite3.OperationalError:
            self.handle_error(None, self.server_address)
        self.desk.daily_prices.tick(self.desk)
        if not self.desk.loading and (self.server_port == 8765 or getattr(self.desk,"report_requested",False)):
            from recommendations import prepare
            prepare(self.desk)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8765)
    default_catalog = ROOT / "work/ast3-p1.json"
    if not default_catalog.is_file():
        default_catalog = ROOT / "examples/over.json"
    parser.add_argument("--over",type=Path,default=default_catalog)
    parser.add_argument("--csv",type=Path)
    parser.add_argument("--db",type=Path,default=ROOT/"work/catalog-review.sqlite")
    parser.add_argument("--dns-browser", action="store_true", help="Start a dedicated Edge profile on this Windows computer.")
    args=parser.parse_args()
    initial = args.csv or next((p for p in (ROOT / "outputs/competitors.csv", ROOT / "catalog_prices.csv",
                                            ROOT / "data/competitors.csv") if p.exists()),
                               ROOT / "outputs/Directshop-GreenPrice-пример.csv")
    with ReviewHTTPServer(("127.0.0.1",args.port),Handler) as server:
        server.desk=Desk(args.over,args.db,initial)
        if args.csv:
            server.desk.replace(initial.name,initial.read_text(encoding="utf-8-sig"))
        elif args.port == 8765:
            server.desk.discovery.start()
        if args.port == 8765 and args.dns_browser:
            launch_dns_browser(args.db.resolve().parent)
        print(f"http://127.0.0.1:{server.server_port}",flush=True)
        with closing(server.desk.db):
            server.serve_forever()
