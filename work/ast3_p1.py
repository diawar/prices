from check_p1_nvme import legacy,procurement_offers
import json,pathlib,xml.etree.ElementTree as ET,concurrent.futures,time
w=pathlib.Path(__file__).parent
feed={p.findtext('sku'):p.findtext('url') for p in ET.parse(w/'ast3-over.xml').getroot()}
def page(i):
    for attempt in range(3):
        try:return legacy['fetch'](i,500)
        except OSError:
            if attempt==2:raise
            time.sleep(1)
first=page(0);out={};pages=first['totalPages']
print('feed',len(feed),'P1 pages',pages,flush=True)
with concurrent.futures.ThreadPoolExecutor(5) as pool:
    for i,p in enumerate(pool.map(lambda n:first if n==0 else page(n),range(pages))):
        assert p['currentPage']==i and p['totalElements']==first['totalElements']
        for r in p['pageItems']:
            k=str(r.get('skuOver'));a=str(r.get('article') or '').strip()
            if k not in feed or r.get('isArchived') or not a:continue
            offers=procurement_offers(r)['offers']
            offers=[o for o in offers if o['origin_city']=='Алматы' and o['purchase_unit_gross']>0]
            out[k]=dict(url=feed[k],article=a,name=r.get('name'),brand=r.get('manufacturer'),p1=min((o['purchase_unit_gross'] for o in offers),default=None),bonus=r.get('priceBonus'),category=r.get('category'))
        if i%35==0:print(i,len(out),flush=True)
(w/'ast3-p1.json').write_text(json.dumps(out,ensure_ascii=False,default=str),encoding='utf8')
print('linked',len(out),flush=True)
