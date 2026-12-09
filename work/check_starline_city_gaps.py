"""Read missing Almaty club prices on the public full product pages, keyed by sku.xml."""
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen
from lxml import etree
from over_regional_cards import price

WORK = Path(__file__).resolve().parent
requested = json.loads((WORK/"starline43-city-check.json").read_text(encoding="utf8"))
with urlopen("https://over-shop.kz/sku.xml",timeout=25) as source:
    feed = {}
    for item in etree.parse(source).getroot():
        sku,url = item.findtext("sku"),item.findtext("url")
        feed.setdefault(sku,set()).add(url)
result = []
for r in requested:
    sku = r["sku"]
    if feed.get(sku) != {r["url"]}:
        raise ValueError(f"SKU {sku}: ссылка в каталоге изменилась")
    value = price(("Алматы",sku,r["url"]),storefront_default=True)
    value["checked_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    result.append(value)
    print(sku,value.get("price",value.get("issue")),flush=True)
    time.sleep(1.4)
out = WORK/"starline43-almaty-verified.json"
temp = out.with_suffix(".tmp")
temp.write_text(json.dumps(result,ensure_ascii=False,indent=1),encoding="utf8")
temp.replace(out)
with (WORK/"expanded-almaty-regional.jsonl").open("a",encoding="utf8") as cache:
    for value in result:
        if value.get("price") or value.get("availability") == "Нет в наличии":
            cache.write(json.dumps(value,ensure_ascii=False)+"\n")
