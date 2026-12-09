import os
from pathlib import Path
import json, urllib.request, runpy, re
from openpyxl import load_workbook
w=Path(__file__).resolve().parent
read=lambda n:json.loads((w/(n+'.json')).read_text(encoding='utf8'))
idx={v['url']:s for s,v in read('ast3-p1').items()}
for v in read('extended-almaty-data')['rows']:idx[v.get('over_source') or v['url']]=v['sku']
book=load_workbook(next((w.parent/'outputs').glob('*подтверждённым*.xlsx')),data_only=True)
skus=sorted({idx[r[1].hyperlink.target] for sh in book for r in sh.iter_rows(min_row=9,max_col=5) if r[1].hyperlink and isinstance(r[4].value,(int,float))})
token=runpy.run_path(os.environ['P1_READER'])['token']
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None
def query(keys):
    f=dict(columnDef='skuOver',label='SKU Over',type='MULTI_SELECT',innerColumn=True,value=keys)
    q=dict(pageSize=100,pageNumber=0,sort=dict(active='skuOver',direction='asc'),filterModels=[f])
    req=urllib.request.Request(os.environ['P1_BASE_URL'].rstrip('/') + '/api/master-catalog/all',data=json.dumps(q).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=25) as response:data=json.load(response,parse_float=str)
    assert {str(v['skuOver']) for v in data['pageItems']}==set(keys)
    return data['pageItems']
if __name__=='__main__':
    rows=sum((query(skus[n:n+40]) for n in range(0,len(skus),40)),[])
    one=next(r for r in rows if str(r['skuOver'])=='88914886')
    keys=[k for k in one if re.search('price|region|cit|dealer|warehouse|skuOver|article',k,re.I)]
    print('keys',keys);print('7500F',[ (k,str(one[k])[:800]) for k in keys if k in ('priceLoan','priceBonus','dealersData') or re.search('region|cit',k,re.I)])
    (w/'dec9-p1-thresholds.json').write_text(json.dumps([{k:r.get(k) for k in keys} for r in rows],ensure_ascii=False),encoding='utf8')
