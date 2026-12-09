from common_stock_check import rows,w,json
from pav3_rom_stock import run as rom
from pav3_probe import fetch
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
import re
def rpc(name,args):
    result=json.loads(fetch('https://alser.kz/mcp',{'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':name,'arguments':args}},{'Content-Type':'application/json','Accept':'application/json, text/event-stream'}))['result']
    return result.get('structuredContent') or json.loads(result['content'][0]['text'])
def check(s):
    r=rows[s];a=r['article'];offers=[];notes=[]
    try:
        v=rom((int(s),r))
        if v:offers.append(dict(v,url=v['source']))
    except Exception as e:notes.append('РОМ '+str(e)[:70])
    try:
        words=set();exact=lambda t: bool(re.search(r'(?<![A-Za-z0-9/\-])'+re.escape(a)+r'(?![A-Za-z0-9/\-]|\s+(?:Plus|Max|Mini)\b)',t,re.I))
        if s=='88948372':words.add('klaviatura-igrovaa-logitech-g413-tkl-se-blackrususbnaintnltactile-switch-920-010447')
        for x in rpc('search_products',dict(query=a,location_id='45',limit=20)).get('products',[]):
            if exact(x['name']):words.add(x['keyword'])
        for key in words:
            p=rpc('get_product_detail',dict(keyword=key,location_id='45',city_code='000000009',include_store_availability=True,include_images=False))
            if not exact(p['name']) and not any(str(x['value']).casefold()==a.casefold() for x in p.get('specifications') or []):continue
            sc=p.get('store_availability') or {};dl=p.get('delivery') or {}
            pickup=any(m.get('type')=='pickup' and m.get('days')==0 for m in dl.get('methods',[]))
            stock=sc.get('city_code')=='000000009' and (sc.get('available_total') or 0)>0
            if p.get('city_specific') and p.get('is_available') and p.get('currency')=='KZT' and p.get('price') and (stock or (pickup and str(dl.get('location_id'))=='45' and p.get('availability')=='in_stock')):
                offers.append(dict(seller='ALSER',price=int(p['price']),url=p['url']+'?loc=45',title=p['name'],condition='В наличии · Павлодар',stores=sc))
            else:notes.append('ALSER · местный остаток не подтверждён')
    except Exception as e:notes.append('ALSER '+str(e)[:70])
    return dict(sku=s,results=offers,notes=notes)
with ThreadPoolExecutor(3) as ex,(w/'common_local_shops.jsonl').open('w',encoding='utf8') as f:
    for v in ex.map(check,rows):f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush()
