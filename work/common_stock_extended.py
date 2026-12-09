import common_stock_check as base
from pav3_ks import lookup
from pav3_kas import product_offers
from common_stock_check import w,rows,json,day,qualifies
from concurrent.futures import ThreadPoolExecutor
import re
def key(s):return re.sub(r'[^a-zа-я0-9]','',s.lower())
others={'54596':'Kingston KC3000 512','88943012':'AENO DI1','88946524':'Samsung QE50Q8F','39976':'Genius FaceCam 1000X','88920793':'Logitech Brio 100 белая','49573':'Rapoo C260','88936752':'Gigabyte 5060 WINDFORCE OC','88950801':'My Passport 2 Tb красный','59043':'Seagate Expansion 4 TB','88910701':'Kingston XS1000 1 ТБ','88928736':'Kingston XS1000 1 ТБ красный','88917838':'Logitech Pro X 2 белый','88911248':'HyperX Cloud III красный','88949069':'Logitech G PRO X SE','88953769':'Apple EarPods 3.5','88915123':'Logitech G Pro Mechanical Gaming','88948372':'Logitech G413 TKL SE','88944559':'Acer OCC401','88935680':'HyperX Haste 2 Core белый','43745':'Asus USB N10 Nano','44040':'Mercusys MW300UM','50651':'TP-Link Archer T3U','88944249':'Archer TX10UB','36805':'TP Link WN821N','52482':'Mercusys MW330HP'}
def verify(s):
    r=rows[s];art=r['article'];out=[];seen=set()
    try:
        for q in [art,others[s]]:
            cards=lookup(q).get('data',[])
            for c in cards[:12]:
                m=c['id'];u='https://kaspi.kz/shop'+c['shopLink']
                if m in seen:continue
                seen.add(m)
                for o in product_offers(m,u).get('offers',[]):
                    if 'over' in o['merchantName'].lower() or o.get('preorder')!=0 or not o.get('price'):continue
                    p=(o.get('deliveryOptions') or {}).get('PICKUP') or {}
                    e=(o.get('deliveryOptions') or {}).get('EXPRESS') or {};pt=e.get('locatedInPoint')
                    status=qualifies(o)
                    if not status and e.get('interCity') is False and pt and pt in (o.get('warehousesWithAvailability') or []) and pt in (o.get('fastExpressPoints') or []) and e.get('deliveryDays')==0 and day(e.get('delivery'))=='2026-12-09' and (e.get('description') or {}).get('deliveryDurationInHours',999)<=3:status='Местный склад · экспресс-доставка'
                    if not status:continue
                    title=o.get('title') or '';ms=o.get('merchantSku') or ''
                    def marker(t):
                        tokens=re.findall('[a-zа-я0-9]+',art,re.I)
                        pat=r'[\s/._-]*'.join(re.escape(t) for t in tokens)
                        return bool(re.search(r'(?<![a-z0-9])'+pat+r'(?![a-z0-9]|[-/][a-z0-9])',t,re.I))
                    if marker(title) or marker(c['title']) or key(ms)==key(art):
                        out.append(dict(price=int(o['price']),seller=o['merchantName'],url=u+'&m='+o['merchantId'],condition=status,masterTitle=c['title'],sellerTitle=title,sellerSKU=ms))
        return dict(sku=s,results=out)
    except Exception as e:return dict(sku=s,results=out,issue=str(e)[:115])
with ThreadPoolExecutor(3) as ex,(w/'common_stock_extended.jsonl').open('w',encoding='utf8') as f:
    for v in ex.map(verify,rows):f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush()
