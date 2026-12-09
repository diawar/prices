from pav2_als import *
from urllib.parse import urlencode
def equal(v,art):
    return ' '.join(str(v or '').split()).casefold()==' '.join(art.split()).casefold()
def exact_label(title,art):
    return bool(re.search(r'(?<![A-Za-z0-9/-])'+re.escape(art)+r'(?![A-Za-z0-9/-])',title,re.I))
def options(row):
    art=row['article']
    r=get('https://alser.kz/search?'+urlencode({'q':art}))
    if not r:return []
    d=BeautifulSoup(r.content,'lxml');out={}
    for a in d.select('a[href]'):
        u=urljoin(str(r.url),a['href'])
        if urlsplit(u).hostname!='alser.kz' or not urlsplit(u).path.startswith('/p/'):continue
        title=a.get_text(' ',strip=True)
        if title:out[u.split('?')[0].split('/p/')[-1]]=title
    return sorted(out,key=lambda key:(not exact_label(out[key],art),compact(art) not in compact(key+' '+out[key]),-len(models(row)&tokens(out[key]))))[:4] if len(out)<12 else [k for k in out if exact_label(out[k],art) or compact(art) in compact(k)][:4]
def check(i,row,keyword):
    p=call('get_product_detail',dict(keyword=keyword,location_id='45',city_code='000000009',include_store_availability=True,include_images=False))
    if not p.get('city_specific') or not p.get('is_available') or p.get('currency')!='KZT' or not p.get('price'):return
    art=row['article']
    verified=any(equal(v['value'],art) for v in p.get('specifications') or [] if any(x in v['name'].lower() for x in ['модель','артикул','партномер','код производителя']))
    if not verified and not exact_label(p['name'],art):return
    if re.match('компьютер |системный блок',p['name'],re.I):return
    delivery=p.get('delivery') or {}
    if str(delivery.get('location_id'))!='45':return
    methods=[m for m in delivery.get('methods',[]) if m.get('type')=='pickup']
    if not methods:return
    pick=min(methods,key=lambda m:(m.get('cost') or 0,m.get('days') or 0))
    days=pick.get('days');cost=pick.get('cost')
    note=('В наличии · самовывоз' if days==0 and p['availability']=='in_stock' else 'Самовывоз под заказ')+' · Павлодар'
    if pick.get('estimated_date'):note+=' '+pick['estimated_date']
    if cost:note+=f' · выдача +{int(cost):,} ₸'.replace(',',' ')
    return dict(i=i,seller='ALSER',price=int(p['price']),source=p['url']+'?loc=45',condition=note,title=p['name'],pickup=pick)
def run(entry):
    i,row=entry
    for k in options(row):
        for attempt in range(2):
            try:
                o=check(i,row,k)
                if o:return o
                break
            except (ValueError,KeyError,TypeError,httpx.HTTPError):pass
if __name__=='__main__':
    out=[]
    with ThreadPoolExecutor(6) as pool:
        for n,o in enumerate(pool.map(run,enumerate(rows)),1):
            if o:out.append(o)
            if n%50==0:print(n,len(out),flush=True)
    (w/'pav2-alser.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf-8')
    print(len(out),flush=True)
