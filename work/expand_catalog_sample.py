"""Read a price-independent sample of likely overlaps before the full crawl."""
import json
import re
import sqlite3
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from catalog_parser import Client, HOSTS, product_urls, read_card

WORK = ROOT / "work"
catalog = json.loads((WORK / "ast3-p1.json").read_text(encoding="utf8"))
known = {r["sku"] for r in json.loads((WORK / "extended-almaty-data.json").read_text(encoding="utf8"))["rows"]}
known.update(r["sku"] for r in json.loads((WORK / "common_city_updated.json").read_text(encoding="utf8")))
codes = defaultdict(set)
for sku, item in catalog.items():
    slug = re.sub("[^a-z0-9]+", "-", (item["article"] or "").lower()).strip("-")
    if len(slug) >= 5 and re.search(r"\d", slug):
        codes[slug].add(sku)


def select(shop, client):
    if shop == "forcecom":
        sources = json.loads((WORK / "multi_market_matches.json").read_text(encoding="utf8"))
        links = [v["Forcecom"]["source"] for v in sources.values() if "Forcecom" in v]
        from itertools import islice
        return list(dict.fromkeys(links + list(islice(product_urls(client, shop), 12))))[:120]
    found = []
    for url in product_urls(client, shop):
        words = re.split("[^a-z0-9]+", url.rstrip("/").rsplit("/", 1)[-1].lower())
        parts = ["-".join(words[i:j]) for i in range(len(words)) for j in range(i+1, min(i+10, len(words))+1)]
        hits = [p for p in parts if p in codes]
        if hits:
            hit = max(hits, key=len)
            found.append((not bool(codes[hit] & known), url))
    return [url for _, url in sorted(found)[:160]]


def collect(shop):
    client = Client(HOSTS[shop], 0.6)
    urls = select(shop, client)
    print(shop, "targets", len(urls), flush=True)
    with sqlite3.connect(WORK / "catalog_extra.sqlite", timeout=30) as db:
        db.execute("CREATE TABLE IF NOT EXISTS cards(shop,url,stamp,payload,error,PRIMARY KEY(shop,url))")
        for url in urls:
            if db.execute("SELECT 1 FROM cards WHERE shop=? AND url=? AND error=''", (shop,url)).fetchone():
                continue
            try:
                rows, error = read_card(client, shop, url), ""
            except (ValueError, OSError) as exc:
                rows, error = [], str(exc)
            with db:
                db.execute("INSERT OR REPLACE INTO cards VALUES(?,?,?,?,?)", (shop,url,
                           datetime.now(timezone.utc).isoformat(timespec="seconds"),json.dumps(rows,ensure_ascii=False),error))
            if error.startswith(("HTTP Error 403","HTTP Error 429","HTTP Error 503")):
                print(shop,error,flush=True)
                break
    print(shop, "done", flush=True)


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(collect, ("arondite", "starlinecomp", "forcecom")))
