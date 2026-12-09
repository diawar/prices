"""Collect the public StarlineComp assortment, including nested product paths."""
import json
import sqlite3
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from lxml import html,etree

WORK = Path(__file__).resolve().parent
sys.path.insert(0,str(WORK.parent))
from catalog_parser import Client, parse_starline, clean, text
import re

host = "starlinecomp.kz"
base = "https://" + host
local = threading.local()
def client():
    if not hasattr(local,"client"):
        local.client = Client(host,1.1)
    return local.client

def fetch(url):
    try:
        doc = html.fromstring(client().get(url), parser=html.HTMLParser(encoding="utf8"))
        row, = parse_starline(doc)
        specs = {}
        for e in doc.xpath('//*[@class="option-item__inner"]'):
            specs[text(e,'.//*[@class="option-title"]')] = text(e,'.//*[@class="option-body"]')
        return (url,json.dumps(row,ensure_ascii=False),json.dumps(specs,ensure_ascii=False),
                text(doc,'//form[contains(@class,"shop2-product")]//input[@name="product_id"]/@value'),"",
                datetime.now(timezone.utc).isoformat(timespec="seconds"))
    except (ValueError,OSError,etree.LxmlError) as exc:
        return (url,"{}","{}","",str(exc),datetime.now(timezone.utc).isoformat(timespec="seconds"))

def links(doc,url):
    return {urljoin(url,h).split("#")[0] for h in doc.xpath('//a/@href') if h and not h.startswith(("#","javascript:"))}

pattern = re.compile(r"/magazin/product/(?:magazin/product/)?[^/]+/?")
def is_product(url):
    p=urlsplit(url)
    return p.hostname == host and not p.query and pattern.fullmatch(p.path)

def category(url):
    try:
        doc = html.fromstring(client().get(url))
        return links(doc,url), ""
    except (ValueError,OSError,etree.LxmlError) as exc:
        return set(),str(exc)

def main():
    root = etree.fromstring(client().get(base+"/sitemap.xml"))
    sitemap = set(root.xpath('//*[local-name()="loc"]/text()'))
    urls = {u for u in sitemap if is_product(u)}
    db = sqlite3.connect(WORK/"starline-full.sqlite")
    db.execute("CREATE TABLE IF NOT EXISTS audit(url TEXT PRIMARY KEY,card,specs,pid,error,stamp)")
    db.execute("CREATE TABLE IF NOT EXISTS listings(url TEXT PRIMARY KEY,links,error)")
    db.execute("CREATE TABLE IF NOT EXISTS targets(url TEXT PRIMARY KEY)")
    def collect(targets,pool):
        day = datetime.now(timezone.utc).date().isoformat()
        done = {u for u, in db.execute("SELECT url FROM audit WHERE error='' AND substr(stamp,1,10)=?",(day,))}
        todo=sorted(targets-done)
        for i,row in enumerate(pool.map(fetch,todo),1):
            with db:
                db.execute("INSERT OR REPLACE INTO audit VALUES(?,?,?,?,?,?)",row)
            if i%100==0: print("cards",i,"/",len(todo),flush=True)
    with ThreadPoolExecutor(4) as pool:
        print("sitemap products",len(urls),flush=True)
        collect(urls,pool)
        queue = {u for u in sitemap if "/magazin/folder/" in u} | {base+"/magazin/"}
        seen=set()
        while queue:
            batch=sorted(queue-seen)
            if not batch:break
            seen.update(batch);queue=set()
            for u,(found,err) in zip(batch,pool.map(category,batch)):
                with db:db.execute("INSERT OR REPLACE INTO listings VALUES(?,?,?)",(u,json.dumps(sorted(found)),err))
                urls.update(x for x in found if is_product(x))
                section=urlsplit(u).path
                queue.update(x for x in found if urlsplit(x).hostname==host and urlsplit(x).path==section
                             and re.fullmatch(r"(?:page|p|pagenumber)=\d+",urlsplit(x).query))
                queue.update(x for x in found if urlsplit(x).hostname==host and x.startswith(base+"/magazin/folder/")
                             and not urlsplit(x).query)
        collect(urls,pool)
    with db:
        db.execute("DELETE FROM targets")
        db.executemany("INSERT INTO targets VALUES(?)",((u,) for u in urls))
    print("catalog products",len(urls),"listing pages",len(seen),"outcomes",db.execute("SELECT error,count(*) FROM audit JOIN targets USING(url) GROUP BY error").fetchall(),flush=True)
    db.close()
    with sqlite3.connect(WORK/"catalog_extra.sqlite",timeout=30) as cache:
        cache.execute("ATTACH DATABASE ? AS crawl",(str(WORK/"starline-full.sqlite"),))
        cache.execute("CREATE TABLE IF NOT EXISTS cards(shop,url,stamp,payload,error,PRIMARY KEY(shop,url))")
        cache.execute("""INSERT OR REPLACE INTO cards(shop,url,stamp,payload,error)
            SELECT 'starlinecomp',url,stamp,CASE WHEN error='' THEN '['||card||']' ELSE '[]' END,error
            FROM crawl.audit JOIN crawl.targets USING(url)""")

if __name__=="__main__":main()
