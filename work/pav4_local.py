from pav3_ks import *
from pav4_white import missing,norm,full
from datetime import datetime,timezone,timedelta
def day(s):return datetime.fromisoformat(s).astimezone(timezone(timedelta(hours=5))).date().isoformat() if s else ''
def queries(i,r):
    art=r['article']
    if i<26:return [art.split()[-2],art.replace(' OEM','')]
    t=r['title'].split(', '+art)[0]
    query=t[t.lower().find(r['brand'].lower()):] if r['brand'] and r['brand'].lower() in t.lower() else t
    return list(dict.fromkeys([art,query.split(' - ')[0][:90]]))
def qualifies(o):
    if o.get('preorder')!=0:return
    opt=o.get('deliveryOptions') or {};p=opt.get('PICKUP') or {}
    if p.get('interCity') is False and o.get('pointsWithAvailability') and p.get('deliveryDays')==0 and day(p.get('delivery'))=='2026-12-08':
        return 'самовывоз 8 декабря'
    e=opt.get('EXPRESS') or {};pt=e.get('locatedInPoint')
    if e.get('interCity') is False and pt and pt in (o.get('warehousesWithAvailability') or []) and pt in (o.get('fastExpressPoints') or []) and e.get('deliveryDays')==0 and day(e.get('delivery'))=='2026-12-08' and (e.get('description') or {}).get('deliveryDurationInHours',999)<=3:
        fee=e.get('deliveryCost')
        return 'местный склад, экспресс-доставка'+(' +'+str(int(fee))+' ₸' if fee else '')
def scan(entry):
    i,r=entry;brand=r['brand'];art=r['article'];seen=set();out=[]
    for q in queries(i,r):
        cards=lookup(q).get('data',[])
        options=[c for c in cards if full(c['title']+' '+c.get('brand',''),brand)]
        def score(c):
            overlap=set(norm(c['title']).split()) & set(norm(r['title']).split())
            return (not full(c['title'],art),-sum(2 if len(k)>3 and any(x.isdigit() for x in k) else 1 for k in overlap))
        for c in sorted(options,key=score)[:4]:
            sku=c['id'];url='https://kaspi.kz/shop'+c['shopLink']
            if sku in seen:continue
            seen.add(sku)
            args={'cityId':city,'id':sku,'limit':50,'page':0,'product':{'brand':c.get('brand',''),'categoryCodes':c.get('categoryCodes',[])},'sortOption':'PRICE','filters':{}}
            for page in range(3):
                args['page']=page
                rr=json.loads(fetch('https://kaspi.kz/yml/offer-view/offers/'+sku,args,{'Content-Type':'application/json','Referer':url}))
                offers=rr.get('offers',[])
                for o in offers:
                    k=o.get('merchantName','')
                    if 'over' in norm(k) or 'овер' in norm(k):continue
                    cond=qualifies(o)
                    if not cond:continue
                    if not o.get('price') or not float(o['price']).is_integer():continue
                    out.append(dict(i=i,seller=k,mid=o['merchantId'],price=int(o['price']),condition='В наличии · Павлодар · '+cond+' (Kaspi)',title=c['title'],offer_title=o.get('title',''),seller_sku=o.get('merchantSku'),source=url+('&' if '?' in url else '?')+'m='+o['merchantId'],points=o.get('pointsWithAvailability') or o.get('warehousesWithAvailability'),master=sku))
                if len(offers)<50 or (page+1)*50>=int(rr.get('total') or 0):break
    return out
def checked(entry):
    for attempt in range(2):
        try:return scan(entry)
        except Exception as ex:
            if attempt:print('error',entry[0],str(ex)[:120],flush=True)
    return []
if __name__=='__main__':
    out=[]
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        for n,rr in enumerate(pool.map(checked,missing.items()),1):
            out.extend(rr)
            if rr or n==143:(w/'pav4-local-candidates.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
            if n%25==0 or n==143:print(n,len(out),flush=True)
