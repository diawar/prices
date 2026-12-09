from pav4_local import scan,day,w,norm
import pav4_local as local
from pathlib import Path
import json,re,concurrent.futures,sys
def read(f):return json.loads((w/f).read_text(encoding='utf8'))
db=read('ast3-p1.json')
rows={r['sku']:r for r in read('common_city_data.json') if not r['city'][2]['comp']}
def qualifies(o):
    if o.get('preorder')!=0:return
    p=(o.get('deliveryOptions') or {}).get('PICKUP') or {}
    if p.get('interCity') is False and o.get('pointsWithAvailability') and p.get('deliveryDays')==0 and day(p.get('delivery'))=='2026-12-09':
        return 'самовывоз 9 декабря'
local.qualifies=qualifies
def run(s):
    try:
        r=rows[s]; offers=scan((int(s),dict(r,title=r['name'],brand=db[s]['brand'])))
        return dict(sku=s,offers=offers)
    except Exception as e:return dict(sku=s,issue=str(e)[:160])
if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(4) as pool,(w/'common_stock_check.jsonl').open('w',encoding='utf8') as f:
        for out in pool.map(run,rows):f.write(json.dumps(out,ensure_ascii=False)+'\n');f.flush()
