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
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from string import Template
from urllib.parse import parse_qs, unquote, urlsplit

from article_match import ArticleIndex, code, is_board_shop_code
from catalog_parser import FIELDS, HOSTS, SHOPS
from category_prices import category_scope, online_offers, render_categories, seller_offers
from kaspi_prices import CITY_IDS, load_kaspi_quotes, refresh as refresh_kaspi, unique_ids
from p1_club_prices import load_club_prices
from price_watch import PriceWatch, select_targets
from regional_prices import best_offers, regional_offers, render_prices
from whitewind_stock import STOCK_FIELDS, StockChecks, read_stock, stock_columns

ROOT = Path(__file__).resolve().parent
STATUSES = ("pending", "manual", "auto", "absent", "error")
SIZE = 35


def app_page(body, section):
    header = Template((ROOT / "review_ui" / "header.html").read_text(encoding="utf-8"))
    current = {f"{name}_current": ' aria-current="page"' if name == section else ""
               for name in ("prices", "categories", "matching", "updates")}
    return body.replace(b"<!-- site-header -->", header.substitute(current).encode("utf-8"), 1)


def tokens(value):
    return set(re.findall(r"[a-zа-яё0-9]+", value.casefold()))


def compact(value):
    return re.sub(r"[^a-zа-яё0-9]", "", value.casefold())


class Desk:
    def __init__(self, catalog, storage, initial):
        self.cache_paths = [storage.resolve().parent / name for name in ("catalog_full.sqlite", "catalog_extra.sqlite")]
        self.whitewind_stock = StockChecks(self.cache_paths[1])
        self.price_watch = PriceWatch(storage.resolve().parent)
        self.kaspi_refresh_pool = ThreadPoolExecutor(max_workers=1)
        self.kaspi_refresh = None
        self.catalog = json.loads(catalog.read_text(encoding="utf-8-sig"))
        self.articles = ArticleIndex(self.catalog)
        self.words = defaultdict(set)
        self.codes = defaultdict(set)
        for sku, item in self.catalog.items():
            article = item.get("article") or ""
            self.codes[compact(article)].add(sku)
            for word in tokens(" ".join([sku, article, item.get("name") or "", item.get("brand") or ""])):
                self.words[word].add(sku)
        self.db = sqlite3.connect(storage)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS dataset(id INTEGER PRIMARY KEY, filename TEXT, content TEXT);
            CREATE TABLE IF NOT EXISTS decisions(id TEXT PRIMARY KEY, action TEXT, sku TEXT, version INTEGER);
        """)
        saved = self.db.execute("SELECT filename,content FROM dataset WHERE id=1").fetchone()
        if saved:
            self.replace(*saved, persist=False)
        else:
            self.replace(initial.name, initial.read_text(encoding="utf-8-sig"))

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
        self.last_sync = 0
        self.url_keys = defaultdict(set)
        for key, row in rows.items():
            self.url_keys[row["shop"], row["url"]].add(key)

    def sync(self):
        if self.filename not in ("Directshop-GreenPrice-пример.csv", "competitors.csv"):
            return
        now = time.monotonic()
        if now - self.last_sync < 15:
            return
        for path in self.cache_paths:
            if not path.is_file():
                continue
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as cache:
                for seq, shop, url, stamp, payload, error in cache.execute(
                    "SELECT rowid,* FROM cards WHERE rowid>? ORDER BY rowid", (self.cache_offsets.get(path, 0),)
                ):
                    if not error and shop in SHOPS:
                        keys = set()
                        for record in json.loads(payload):
                            raw = dict.fromkeys(FIELDS, "")
                            raw.update(record, shop=shop, url=url, checked_utc=stamp)
                            key, row = self.prepare(raw)
                            self.rows[key] = row
                            keys.add(key)
                        for key in self.url_keys[shop, url] - keys:
                            self.rows.pop(key, None)
                        self.url_keys[shop, url] = keys
                    self.cache_offsets[path] = seq
        self.last_sync = now

    def state(self, r):
        action, sku, version = self.decisions.get(r["id"], ("", "", 0))
        if action:
            return action, sku, version
        if r.get("error"):
            return "error", "", version
        if r["over_sku"] in self.catalog:
            return "auto", r["over_sku"], version
        return "pending", "", version

    def queue(self, params):
        self.sync()
        counts = Counter()
        groups = Counter()
        current = params.get("status", "pending")
        page = max(0, int(params.get("page", 0)))
        selected = []
        for r in self.rows.values():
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
        return dict(rows=items, counts=counts, groups=sorted(groups), total=len(selected),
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

    def export(self):
        self.sync()
        stream = io.StringIO()
        cols = list(dict.fromkeys(self.fields + [*STOCK_FIELDS,"review_status","final_over_sku","final_over_url"]))
        writer = csv.DictWriter(stream, cols, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        labels = dict(zip(STATUSES,["На проверке","Вручную","Автоматически","Нет в каталоге","Ошибка карточки"]))
        stock = read_stock(self.whitewind_stock.cache)
        for r in self.rows.values():
            status, sku, _ = self.state(r)
            rec = dict(r,review_status=labels[status],final_over_sku=sku,final_over_url=self.catalog.get(sku,{}).get("url",""))
            if r["shop"] == "whitewind":
                rec.update(stock_columns(r, stock))
            writer.writerow({k:("'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v) for k,v in rec.items()})
        return stream.getvalue().encode("utf-8-sig")

    def prices(self, params):
        self.sync()
        stock = read_stock(self.whitewind_stock.cache)
        offers = best_offers(self.catalog, self.rows.values(), self.state, stock,
                             self.whitewind_stock.cache.parent)
        template = Template((ROOT / "review_ui" / "prices.html").read_text(encoding="utf-8"))
        work = self.whitewind_stock.cache.parent
        prices = load_club_prices(work)
        kaspi = load_kaspi_quotes(work, unique_ids(work, self.catalog))
        return render_prices(params, self.catalog, offers, prices, kaspi, template).encode("utf-8")

    def monitor_prices(self, action):
        if action in {"start", "check"} and not self.price_watch.has_sample():
            self.sync()
            self.price_watch.seed(select_targets(self.rows.values(), self.catalog, self.state))
        return self.price_watch.command(action)

    def prices_by_category(self, params):
        self.sync()
        comparing_stores, scope, _ = category_scope(params)
        work = self.whitewind_stock.cache.parent
        if params.get("view") == "kaspi":
            observed = load_kaspi_quotes(work, unique_ids(work, self.catalog), scope)
            offers = {}
            for sku, cities in observed.items():
                quote = cities[scope]
                offers[sku] = {}
                if quote:
                    offers[sku]["Kaspi"] = {**quote, "price": quote["net"], "seller": "Kaspi · " + quote["seller"]}
        else:
            stock = read_stock(self.whitewind_stock.cache)
            if scope == "online":
                quotes = online_offers(self.catalog, self.rows.values(), self.state, stock)
            else:
                quotes = (
                    (sku, offer) for sku, city, offer in regional_offers(
                        self.catalog, self.rows.values(), self.state, stock, work
                    ) if city == scope
                )
            offers = seller_offers(quotes)
        template = Template((ROOT / "review_ui" / "price_categories.html").read_text(encoding="utf-8"))
        prices = {} if comparing_stores else load_club_prices(work)
        return render_categories(params, self.catalog, offers, template, prices).encode("utf-8")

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
        if mime.startswith("text/csv"):
            self.send_header("Content-Disposition",'attachment; filename="catalog-reviewed.csv"')
        self.send_header("Content-Length",str(len(value)))
        self.end_headers()
        self.wfile.write(value)

    def serve(self, post):
        host=self.headers.get("Host","")
        port=self.server.server_port
        if host not in (f"127.0.0.1:{port}",f"localhost:{port}") or (post and self.headers.get("Origin")!="http://"+host):
            return self.reply({"error":"Недопустимый источник"},status=403)
        path=urlsplit(self.path)
        q={k:v[0] for k,v in parse_qs(path.query).items()}
        desk=self.server.desk
        try:
            if post:
                size=int(self.headers.get("Content-Length","0"))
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
                    return self.reply(desk.monitor_prices(json.loads(body)["action"]))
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
                return self.reply(desk.price_watch.snapshot())
            if path.path=="/api/search":
                return self.reply(desk.suggestions(desk.rows[q["id"]],q.get("q","")))
            if path.path=="/export.csv":
                return self.reply(desk.export(),"text/csv; charset=utf-8")
            if path.path == "/prices":
                return self.reply(app_page(desk.prices(q), "prices"), "text/html; charset=utf-8")
            if path.path == "/price-categories":
                return self.reply(app_page(desk.prices_by_category(q), "categories"), "text/html; charset=utf-8")
            if path.path == "/updates":
                page = (ROOT / "review_ui" / "updates.html").read_bytes()
                return self.reply(app_page(page, "updates"), "text/html; charset=utf-8")
            if path.path=="/almaty":
                report = ROOT / "outputs/almaty-arondite-starlinecomp.html"
                if report.exists():
                    return self.reply(report.read_bytes(),"text/html; charset=utf-8")
                return self.reply({"error":"Сравнение ещё не собрано"},status=404)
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
        self.serve(False)

    def do_POST(self):
        self.serve(True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8765)
    default_catalog = ROOT / "work/ast3-p1.json"
    if not default_catalog.is_file():
        default_catalog = ROOT / "examples/over.json"
    parser.add_argument("--over",type=Path,default=default_catalog)
    parser.add_argument("--csv",type=Path)
    parser.add_argument("--db",type=Path,default=ROOT/"work/catalog-review.sqlite")
    args=parser.parse_args()
    initial = args.csv or next((p for p in (ROOT / "outputs/competitors.csv", ROOT / "catalog_prices.csv",
                                            ROOT / "data/competitors.csv") if p.exists()),
                               ROOT / "outputs/Directshop-GreenPrice-пример.csv")
    with HTTPServer(("127.0.0.1",args.port),Handler) as server:
        server.desk=Desk(args.over,args.db,initial)
        if args.csv:
            server.desk.replace(initial.name,initial.read_text(encoding="utf-8-sig"))
        print(f"http://127.0.0.1:{server.server_port}",flush=True)
        with closing(server.desk.db):
            server.serve_forever()
