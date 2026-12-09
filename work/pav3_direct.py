from pav3_ks import *
from pav3_rom import rows
from urllib.parse import urljoin
def clean(s):return ' '.join(s.split())
def doc(u):return html.fromstring(fetch(u).decode('utf8','replace'))
def read(f):return json.loads((w/(f+'.json')).read_text(encoding='utf8'))
tm={a.rsplit('-',1)[-1]:a for a in re.findall(r'<loc>([^<]+/p/[^<]+)</loc>',(w/'pav-map-T').read_text(encoding='utf-8-sig'))}
def td(o):
    url=tm.get(o['merchantSku'])
    if not url:return
    d=doc(url);state=json.loads(d.xpath('string(//script[@id="__NEXT_DATA__"])'))['props']['pageProps']
    prod=state['initialState']['productInfoStore']['productInfo']
    stores=[s for s in state['stockPoints'] if 'Павлодар' in s['address'] and s.get('stock',0)>0]
    if not (prod['isAvailable'] and stores and int(prod['price'])>0):return
    s=stores[0]
    return dict(o,price=int(prod['price']),source=url,stock_url=o['source'],condition='В наличии · '+s['address'].replace('Казахстан, Павлодар, ',''))
def sul(o):
    from urllib.parse import quote
    i=o['i'];article=rows[i]['article'];q=quote(article,safe='')
    with urllib.request.urlopen(urllib.request.Request('https://www.sulpak.kz/Search?query='+q,headers={'User-Agent':'Mozilla/5.0'}),timeout=14) as res:
        u=res.url;d=html.fromstring(res.read().decode('utf8','replace'))
    paths=([u] if '/g/' in u else [])+[urljoin(u,a) for a in d.xpath('//a[starts-with(@href,"/g/")]/@href')]
    if i==194:paths.insert(0,'https://www.sulpak.kz/g/naushniki-apple-myqy3zma')
    if i==290:paths.insert(0,'https://www.sulpak.kz/g/smartfoniy-apple-iphone-17-pro-max-256gb-cosmic-orange-mfyn4hxa')
    for u in list(dict.fromkeys(paths))[:5]:
        url='/'.join(u.split('/')[:5]).split('?')[0]+'/pavlodar';d=doc(url)
        title=clean(d.xpath('string(//h1)')); words=[clean(t) for t in d.xpath('//body//text()[not(ancestor::script or ancestor::style)]') if t.strip()]
        if 'комплект' in title.lower() and 'комплект' not in rows[i]['title'].lower():continue
        match=re.sub(r'[^a-z0-9]','',article.lower())
        if not any(match in re.sub(r'[^a-z0-9]','',v.lower()) for v in (title,url)):continue
        avail=re.search(r'Есть в наличии\s+в Павлодаре\s+в (\d+) магазин', ' '.join(words))
        price=re.sub(r'\D','',d.xpath('string((//*[contains(concat(" ",normalize-space(@class)," ")," product__price ")])[1])'))
        if avail and 'Павлодар' in title and price and int(price)>0:
            return dict(o,price=int(price),source=url,stock_url=o['source'],condition='В наличии · магазинов в Павлодаре: '+avail[1])
def check(o):
    try:return (td if o['mid']=='18430177' else sul)(o)
    except Exception as e:print(o['i'],str(e)[:80],flush=True)
if __name__=='__main__':
    raw=read('pav3-kascandidates')+read('pav3-kasextra')
    pairs={(o['i'],o['mid']):o for o in raw if o['mid'] in ['18430177','Sulpak'] and o['i'] not in (151,275)}
    with concurrent.futures.ThreadPoolExecutor(5) as pool:out=[v for v in pool.map(check,pairs.values()) if v]
    (w/'pav3-direct.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
    print([(o['i'],o['mid'],o['price'],o['condition']) for o in out])
