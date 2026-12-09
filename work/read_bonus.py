import os
import concurrent.futures
import json
from pathlib import Path
import runpy
from collections import Counter

work = Path(__file__).resolve().parent
fetch = runpy.run_path(os.environ['P1_READER'])['fetch']
first = fetch(0, 500)
print('Available price fields:', [k for k in first['pageItems'][0] if 'price' in k.lower()], flush=True)
fields = ('skuOver', 'name', 'article', 'priceSpecial', 'priceLoan', 'priceBonus', 'isArchived')
pages, total = first['totalPages'], first['totalElements']
rows = []
targets = {str(r['sku']) for r in json.loads((work/'extended-almaty-data.json').read_text(encoding='utf-8'))['rows']}
paths = Counter()
keys = set()
examples = {}
def inspect(item, prefix=''):
    if isinstance(item, dict):
        for k, v in item.items():
            if 'special' in k.lower():
                paths[prefix + k] += 1
            inspect(v, prefix + k + '.')
    elif isinstance(item, list) and item:
        inspect(item[0], prefix + '[].')
scanned = 0
with concurrent.futures.ThreadPoolExecutor(5) as pool:
    for n, page in enumerate(pool.map(lambda i: first if i == 0 else fetch(i, 500), range(pages))):
        assert page['currentPage'] == n
        scanned += len(page['pageItems'])
        for r in page['pageItems']:
            if str(r.get('skuOver')) in targets:
                inspect(r)
                keys.update(r)
                if str(r['skuOver']) == '58593':
                    examples = {k:v for k,v in r.items() if k not in ['dealersData','skuKaspi']}
                rows.append({k: r.get(k) for k in fields})
(work / 'bonus_source.json').write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
print(total, len(rows), paths)
print(sorted(keys))
print(json.dumps(examples, ensure_ascii=True)[:5000])
