from pav3_ks import *
from pav3_rom import rows
from datetime import datetime,timezone,timedelta
from collections import Counter
def norm(s):return re.sub(r'[^a-z0-9а-я]+','',s.lower())
def exact(s,code):
    return bool(re.search(r'(?<![a-z0-9/+-])'+re.escape(code)+r'(?![a-z0-9/+-])',s,re.I))
def scan(entry):
    i,row=entry;art=row['article'];brand=norm(row.get('brand') or '')
    results=[];seen=set()
    for q in queries(i,row):
        cards=lookup(q).get('data',[])
        possible=[c for c in cards if c.get('shopLink') and (norm(c.get('brand') or '')==brand or (brand and brand in norm(c['title'])))]
        possible.sort(key=lambda c:not exact(c['title'],art))
        for card in possible[:3]:
            sku=card['id'];url='https://kaspi.kz/shop'+card['shopLink']
            if sku in seen:continue
            seen.add(sku)
            args={'cityId':city,'id':sku,'limit':50,'page':0,'product':{'brand':card.get('brand',''),'categoryCodes':card.get('categoryCodes',[])},'sortOption':'PRICE','filters':{}}
            for page in range(6 if i>=290 else 3):
                args['page']=page
                rr=json.loads(fetch('https://kaspi.kz/yml/offer-view/offers/'+sku,args,{'Content-Type':'application/json','Referer':url}))
                offers=rr.get('offers',[])
                for o in offers:
                    k=o.get('merchantName','');pick=(o.get('deliveryOptions') or {}).get('PICKUP') or {}
                    if 'over' in norm(k) or 'овершоп' in norm(k):continue
                    if pick.get('interCity') is not False or pick.get('deliveryDays')!=0 or o.get('preorder')!=0 or not o.get('pointsWithAvailability'):continue
                    tm=pick.get('delivery')
                    if not tm or datetime.fromisoformat(tm).astimezone(timezone(timedelta(hours=5))).date().isoformat()!='2026-12-08':continue
                    if not (exact(card['title'],art) or exact(o.get('title',''),art) or o.get('merchantSku','').casefold()==art.casefold() or cpu_equal(row,card,o)):continue
                    if not float(o['price']).is_integer() or o['price']<=0:continue
                    results.append(dict(i=i,seller=k,mid=o['merchantId'],source=url+('&' if '?' in url else '?')+'m='+o['merchantId'],price=int(o['price']),condition='В наличии · Павлодар · самовывоз сегодня, Kaspi',title=card['title'],offer_title=o.get('title',''),merchantSku=o.get('merchantSku'),points=o['pointsWithAvailability'],pickup=tm))
                if len(offers)<50 or (page+1)*50>=int(rr.get('total') or 0):break
    return results
def cpu_equal(row,card,o):
    if row['group']!='Процессоры':return False
    art=row['article']
    cpu=art.removesuffix(' OEM').removesuffix(' BOX')
    return cpu!=art and any(exact(s,cpu) and exact(s,art.rsplit(' ',1)[-1]) for s in [card['title'],o.get('title','')])
def queries(i,row):
    if not EXTRA:return [row['article']]
    if i>=290:
        return [['Apple iPhone 17 Pro Max 256Gb оранжевый'],['Apple iPhone Air 256Gb черный'],['Apple iPhone 17 Pro Max 1Tb оранжевый'],['TTEC Tempus 44mm']][i-290]
    if i<25:return [row['article'].removesuffix(' OEM').removesuffix(' BOX')]
    return [row['title'].split(',')[0].split(' / ')[0]]
import sys
EXTRA='--extra' in sys.argv
def checked(e):
    for attempt in range(2):
        try:return scan(e)
        except Exception as ex:
            if attempt:print('failed',e[0],str(ex)[:96],flush=True)
    return []
if __name__=='__main__':
    out=[]
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        entries=[(i,r) for i,r in enumerate(rows) if not EXTRA or i<25 or 151<=i<=261 or i>=290]
        for n,result in enumerate(pool.map(checked,entries),1):
            out.extend(result)
            if n%30==0 or n==len(entries):print(n,len(out),len(set(o['i'] for o in out)),flush=True)
            if result or n==len(entries):(w/('pav3-kasextra.json' if EXTRA else 'pav3-kascandidates.json')).write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
