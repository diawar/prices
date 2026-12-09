import json
import sys
from concurrent.futures import ThreadPoolExecutor

import httpx
from bs4 import BeautifulSoup
from bulk_retail import BASE, clean, over_card
from extended_market_lookup import candidates


def probe(row):
    r = httpx.get(row['url'], timeout=12, follow_redirects=True)
    doc = BeautifulSoup(r.content, 'lxml')
    text = [clean(x) for x in doc.stripped_strings]
    index = [(i, line) for i, line in enumerate(text) if 'клубн' in line.lower() or 'онлайн цена' in line.lower()]
    h1 = doc.h1 and doc.h1.get_text(' ', strip=True)
    at = next((i for i, line in enumerate(text) if h1 and line == clean(h1)), -1)
    with httpx.Client(follow_redirects=True, timeout=12) as client:
        price = over_card(client, row)
    return row['group'], r.status_code, str(r.url), price, h1, [(i, text[max(0,i-3):i+13]) for i, _ in index[:2]]


rows = json.loads((BASE / 'extended_market_candidates.json').read_text(encoding='utf-8'))
sys.stdout.reconfigure(encoding='utf-8')
with ThreadPoolExecutor(max_workers=6) as ex:
    for result in ex.map(probe, candidates(rows, 2)):
        print(json.dumps(result, ensure_ascii=False))
