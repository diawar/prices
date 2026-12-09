import os
import json
from pathlib import Path
import runpy
import urllib.request
w=Path(__file__).resolve().parent
token=runpy.run_path(os.environ['P1_READER'])['token']
skus=[str(p['sku']) for p in json.loads((w/'extended-almaty-data.json').read_text(encoding='utf-8'))['rows']]
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args): return None
def query(keys):
    f=dict(columnDef='skuOver',label='SKU Over',type='MULTI_SELECT',innerColumn=True,value=keys)
    q=dict(pageSize=100,pageNumber=0,sort=dict(active='skuOver',direction='asc'),filterModels=[f])
    req=urllib.request.Request(os.environ['P1_BASE_URL'].rstrip('/') + '/api/master-catalog/all',data=json.dumps(q).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=25) as response: data=json.load(response,parse_float=str)
    rs=data['pageItems']
    assert {str(r['skuOver']) for r in rs}==set(keys), ('Unexpected response size',len(rs),len(keys))
    return [{k:r.get(k) for k in ('skuOver','article','priceSpecial','priceLoan','priceBonus','isArchived')} for r in rs]
sample=query(['58593'])
print(sample,flush=True)
rows=sum((query(skus[i:i+50]) for i in range(0,len(skus),50)),[])
print('special present',sum(r['priceSpecial'] is not None for r in rows),'of',len(rows))
(w/'bonus_by_sku.json').write_text(json.dumps(rows,ensure_ascii=False),encoding='utf-8')
