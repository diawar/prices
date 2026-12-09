"""Find literal manufacturer-article candidates to inspect for this report."""
import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path
from unicodedata import normalize

WORK = Path(__file__).resolve().parent

def clean(value):
    return " ".join(normalize("NFKC",value).casefold().translate(str.maketrans("‐‑–—","----")).split())

def candidates():
    catalog = json.loads((WORK / "ast3-p1.json").read_text(encoding="utf8"))
    codes = defaultdict(list)
    for sku,r in catalog.items():
        code = clean(r.get("article") or "")
        if code and any(c.isdigit() for c in code):
            codes[code].append(sku)
    with sqlite3.connect(WORK / "starline-full.sqlite") as db:
        for url,raw,specs,pid in db.execute("SELECT url,card,specs,pid FROM audit WHERE error='' ORDER BY url"):
            r = json.loads(raw)
            terms = set()
            vals = [r["name"],r["article"]] + [value for key,value in json.loads(specs).items()
                      if clean(key) in ("код производителя","артикул производителя","модель","партномер","mpn","part number")]
            for value in vals:
                v = clean(value)
                if v in codes: terms.add(v)
                for group in re.split(r'[(),;\[\]"«»]',v):
                    words = group.strip().split()
                    for i in range(len(words)):
                        for j in range(i+1,min(i+8,len(words))+1):
                            part = " ".join(words[i:j])
                            if part in codes and len(part)>=4: terms.add(part)
            for part in sorted(terms):
                for s in codes[part]:
                    yield pid,s,r,catalog[s],url,part

if __name__=="__main__":
    for pid,s,r,item,url,part in candidates():
        print(f"{pid} {s} | {part} | {r['name']} | {item['name']}")
