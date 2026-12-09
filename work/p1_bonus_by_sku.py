import os
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import runpy
import urllib.request
from urllib.error import HTTPError
import time
w=Path(__file__).resolve().parent
token=runpy.run_path(os.environ['P1_READER'])['token']
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args): return None
def read(sku):
    assert sku.isdigit()
    req=urllib.request.Request(os.environ['P1_BASE_URL'].rstrip('/') + '/api/master-catalog/'+sku,headers={'Authorization':'Bearer '+token,'Accept':'application/json'})
    for attempt in range(3):
        try:
            with urllib.request.build_opener(NoRedirect()).open(req,timeout=20) as response:
                r=json.load(response,parse_float=str)
            break
        except OSError as err:
            if attempt==2 or isinstance(err,HTTPError) and err.code in (401,403,404):raise
            time.sleep(2)
    if str(r.get('skuOver'))!=sku:
        raise ValueError('Unexpected SKU or wrapper: '+str(list(r)[:30]))
    return {k:r.get(k) for k in ('skuOver','article','priceSpecial','priceLoan','priceBonus','isArchived')}
skus=[str(p['sku']) for p in json.loads((w/'extended-almaty-data.json').read_text(encoding='utf-8'))['rows']]
sample=read('58593')
print(sample,flush=True)
with ThreadPoolExecutor(4) as pool:
    rows=list(pool.map(lambda s: sample if s=='58593' else read(s), skus))
assert len({r['skuOver'] for r in rows})==len(skus)
print('present',sum(r['priceSpecial'] is not None for r in rows),'of',len(rows))
(w/'bonus_by_sku.json').write_text(json.dumps(rows,ensure_ascii=False),encoding='utf-8')
