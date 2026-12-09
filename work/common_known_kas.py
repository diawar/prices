from common_direct_check import book,rows,ref,w
from common_stock_check import qualifies
from pav3_kas import product_offers
from urllib.parse import urlsplit
import json,re,concurrent.futures
jobs={}
for sh in book:
    s=None
    for row in sh.iter_rows(min_row=9,max_col=6):
        b,e,f=row[1],row[4],row[5]
        if b.hyperlink and e.value is not None:s=ref.get(b.hyperlink.target)
        if s and f.hyperlink:
            u=f.hyperlink.target;m=re.search(r'-(\d+)/?(?:\?|$)',u)
            if 'kaspi.kz/shop/p/' in u and m:jobs[s,m[1]]=u.split('?')[0]+'?c=551010000'
def read_pair(item):
    (s,master),u=item;out=[]
    try:
        for o in product_offers(master,u).get('offers',[]):
            if not qualifies(o) or 'over' in o['merchantName'].casefold() or not o.get('price'):continue
            out.append(dict(sku=s,master=master,price=int(o['price']),seller=o['merchantName'],source=u+'&m='+o['merchantId'],offer_title=o.get('title',''),seller_sku=o.get('merchantSku'),points=o['pointsWithAvailability']))
        return dict(sku=s,offers=out)
    except Exception as e:return dict(sku=s,issue=str(e)[:150])
with concurrent.futures.ThreadPoolExecutor(3) as ex,(w/'common_known_kas.jsonl').open('w',encoding='utf8') as f:
    for v in ex.map(read_pair,jobs.items()):f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush()
