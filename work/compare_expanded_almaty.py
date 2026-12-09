"""Refresh the Almaty comparison from the collected cards and verified regional prices."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html import escape
import json
import re
from pathlib import Path
import sqlite3
import sys

from over_regional_cards import price as regional_price, settings
from urllib.request import Request, urlopen
from urllib.parse import urlencode, urlsplit
from lxml import html

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from catalog_parser import index_over, SHOPS

WORK = ROOT / "work"
cached_only = "--cached-only" in sys.argv
index = index_over(WORK / "ast3-p1.json")
confirmed = {}
for r in json.loads((WORK / "common_city_updated.json").read_text(encoding="utf8")):
    city = r["city"][0]
    if city["club"]:
        confirmed[r["sku"]] = (city["club"], city.get("clubSource") or r["url"])
cache = WORK / "expanded-almaty-regional.jsonl"
for filename in ("over-city-listings.jsonl", "dec9-confirmed-club.jsonl"):
    for line in (WORK / filename).read_text(encoding="utf8").splitlines():
        r = json.loads(line)
        if r.get("city") == "Алматы" and r.get("price"):
            confirmed.setdefault(r["sku"], (r["price"], r.get("listing") or r["url"]))
attempted = set()
unavailable = {}
if cache.exists():
    for line in cache.read_text(encoding="utf8").splitlines():
        r = json.loads(line)
        if datetime.fromtimestamp(cache.stat().st_mtime).date() == datetime.now().date():
            attempted.add(r["sku"])
        if r.get("price"):
            confirmed[r["sku"]] = (r["price"], r["url"])
            unavailable.pop(r["sku"],None)
        elif r.get("city") == "Алматы" and r.get("availability") == "Нет в наличии" and r.get("issue") == "no published club price":
            unavailable[r["sku"]] = r["url"]

starline_review_path = WORK / "starline-verified-articles.json"
starline_review = json.loads(starline_review_path.read_text(encoding="utf8")) if starline_review_path.exists() else {}
with sqlite3.connect(WORK / "catalog_extra.sqlite") as db:
    offers = {}
    for shop,url,stamp,payload in db.execute("SELECT shop,url,stamp,payload FROM cards WHERE error='' AND shop IN ('arondite','starlinecomp')"):
        for row in json.loads(payload):
            sku = index.compare(row).get("over_sku")
            if shop == "starlinecomp" and url in starline_review:
                checked = starline_review[url]
                item = index.catalog.get(checked["sku"])
                if item and item["article"] == checked["article"] and row["name"] == checked["name"]:
                    sku = checked["sku"]
            if not sku or not row["price_kzt"] or row["availability"] != "В наличии":
                continue
            if shop == "arondite" and "Алматы" not in row["pickup_note"]:
                continue
            amount = int(float(row["price_kzt"]))
            key = (sku,shop)
            if key not in offers or amount < offers[key][0]:
                offers[key] = (amount,url,row["pickup_note"] or "В наличии на сайте, склад не указан")

missing = sorted({sku for sku,_ in offers if not cached_only and sku not in confirmed and sku not in attempted})
def almaty_price(job):
    observation = regional_price(job, storefront_default=True)
    if observation.get("issue") == "region":
        return regional_price(job)
    return observation

with ThreadPoolExecutor(3) as pool, cache.open("a", encoding="utf8") as log:
    jobs = [("Алматы",s,index.catalog[s]["url"]) for s in missing]
    for r in pool.map(almaty_price, jobs):
        if r.get("price"):
            confirmed[r["sku"]] = (r["price"], r["url"])
        elif r.get("availability") == "Нет в наличии":
            unavailable[r["sku"]] = r["url"]
        log.write(json.dumps(r,ensure_ascii=False)+"\n")
        log.flush()

# Listing pages can still serve regional club prices when a detail page is unavailable.
paths = {urlsplit(index.catalog[sku]["url"]).path.rstrip("/"):sku for sku,_ in offers
         if not cached_only and sku not in confirmed and sku not in unavailable}
last_page = {}
def listing(url):
    region = settings["Алматы"]
    request = Request(url,headers={"User-Agent":"Mozilla/5.0","Cookie":f"current_region={region['ID']}; current_location={region['LOCATION_ID']}"})
    try:
        with urlopen(request,timeout=12) as response:
            page = html.fromstring(response.read().decode("utf8"))
    except OSError:
        return []
    selected = page.xpath('//*[contains(concat(" ",@class," ")," js_city_chooser ")]/span[1]/text()')
    if {v.strip() for v in selected if v.strip()} != {"Алматы"}:
        return []
    if "?" not in url:
        pages = [int(n) for href in page.xpath('//a/@href') for n in re.findall(r'[?&]PAGEN_2=(\d+)',href)]
        last_page[url] = max(pages, default=1)
    result = []
    for item in page.xpath('//*[@data-id and contains(concat(" ",@class," ")," item-parent ")]'):
        href = item.xpath('string(.//a[contains(concat(" ",@class," ")," thumb ")]/@href)')
        path = urlsplit(href).path.rstrip("/")
        if path not in paths or item.get("data-id") != path.rsplit("/",1)[-1]:
            continue
        words = [" ".join(v.split()) for v in item.xpath(".//text()[not(ancestor::script or ancestor::style)]") if v.strip()]
        if words.count("Клубная цена") == 1:
            amount = "".join(words[words.index("Клубная цена")+1:][:1]).replace(" ","")
            if amount.isdigit() and int(amount)>0:
                result.append({"sku":paths[path],"price":int(amount),"url":url})
    return result

categories = sorted({"https://over-shop.kz" + p.rsplit("/",1)[0]+"/" for p in paths})
with ThreadPoolExecutor(3) as pool, cache.open("a",encoding="utf8") as log:
    for results in pool.map(listing,categories):
        for r in results:
            confirmed[r["sku"]] = (r["price"],r["url"])
            log.write(json.dumps(r,ensure_ascii=False)+"\n")

# The public regional search can return the exact item even when its detail page
# returns 503. listing() verifies both the regional selector and the product ID.
with ThreadPoolExecutor(3) as pool, cache.open("a",encoding="utf8") as log:
    for field,extra in (("sku",{"type":"catalog"}),("article",{"type":"catalog"}),("sku",{})):
        todo = sorted({s for s,shop in offers if not cached_only and shop == "starlinecomp"
                       and s not in confirmed and s not in unavailable})
        queries = ["https://over-shop.kz/catalog/?" + urlencode(
            {"q":s if field == "sku" else index.catalog[s]["article"], **extra}) for s in todo]
        for results in pool.map(listing,queries):
            for r in results:
                confirmed[r["sku"]] = (r["price"],r["url"])
                log.write(json.dumps(r,ensure_ascii=False)+"\n")
    # Walk only categories that still have an unpriced StarlineComp match.
    for page_num in range(2, max(last_page.values(),default=1)+1):
        need = {index.catalog[s]["url"].rstrip("/").rsplit("/",1)[0]+"/"
                for s,shop in offers if shop == "starlinecomp" and s not in confirmed}
        urls = [url+"?PAGEN_2="+str(page_num) for url in sorted(need) if last_page.get(url,1)>=page_num]
        if not urls:
            break
        for results in pool.map(listing,urls):
            for r in results:
                confirmed[r["sku"]] = (r["price"],r["url"])
                log.write(json.dumps(r,ensure_ascii=False)+"\n")

def link(url, label):
    return '<a target="_blank" rel="noopener" href="'+escape(url,quote=True)+'">'+escape(label)+'</a>'

def money(n):
    return f"{n:,.0f}".replace(",", " ")

counts = Counter()
wins = Counter()
table = []
for (sku,shop),(amount,url,stock) in sorted(offers.items(), key=lambda x:(index.catalog[x[0][0]]["category"],index.catalog[x[0][0]]["name"],x[0][1])):
    item = index.catalog[sku]
    club,source = confirmed.get(sku, (None, item["url"]))
    diff = club - amount if club else None
    if club:
        counts[shop] += 1
        wins[shop] += diff > 0
    club_cell = link(source,money(club)) if club else "—"
    if not club and sku in unavailable:
        club_cell = link(unavailable[sku],"Нет в наличии")
    cells = [escape(item["category"]),link(item["url"],item["name"]),escape(item["article"]),escape(sku),
             club_cell,link(url,SHOPS[shop]),money(amount),
             money(diff) if club else "—",f"{diff/amount:+.1%}".replace(".",",") if club else "—",escape(stock)]
    css = "" if not diff else ("loss" if diff > 0 else "win")
    table.append("<tr>"+"".join(f'<td class="{css if i in (7,8) else ""}">{v}</td>' for i,v in enumerate(cells))+"</tr>")
headers = ["Категория","Товар OVER","Артикул","SKU OVER","Клубная OVER, ₸","Продавец и источник","Цена, ₸","OVER дороже на, ₸","OVER дороже, %","Наличие у продавца"]
legend = " · ".join(f"{SHOPS[s]} — {counts[s]} сравнений, из них продавец дешевле в {wins[s]}" for s in ("arondite","starlinecomp"))
page = f"""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Алматы · OVER и конкуренты</title><style>body{{font:13px 'Segoe UI',sans-serif;margin:24px;color:#18382e}}
h1{{font-size:22px}}table{{border-collapse:collapse;width:100%}}th{{position:sticky;top:0;background:#194335;color:white}}td,th{{padding:6px;text-align:left;border-bottom:1px solid #dee6e2}}a{{color:#0a6452}}.loss{{color:#c41620;font-weight:bold}}.win{{color:#07832a;font-weight:bold}}</style>
<h1>Алматы · Клубная цена OVER и конкуренты</h1><p>{datetime.now():%d.%m.%Y} · {legend}</p>
<p>Разница в процентах рассчитана от цены продавца. Прочерк означает, что городская клубная цена требует подтверждения.</p>
<table><thead><tr>{''.join('<th>'+escape(v)+'</th>' for v in headers)}</tr></thead><tbody>{''.join(table)}</tbody></table></html>"""
output = ROOT / "outputs/almaty-arondite-starlinecomp.html"
temporary = output.with_suffix(".tmp")
temporary.write_text(page,encoding="utf8")
temporary.replace(output)
print("offers",Counter(sh for _,sh in offers),"priced",counts,"seller cheaper",wins)
