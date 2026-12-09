from ast2_retail import clean, doc, fetch, w, json, re, html, urllib, ast, urlencode, urljoin
from ast2_rash import stock
from pav4_white import xclass,txt,get as city_get
from collections import defaultdict,Counter
import concurrent.futures,sys,threading
def read(name):return json.loads((w/(name+'.json')).read_text(encoding='utf8'))
def words(value):return re.findall(r'[a-zа-яё0-9]+',str(value).casefold())
def key(value):return ''.join(words(value))
items=read('ast3-p1');ids=defaultdict(list)
for sku,r in items.items():
    a=key(r['article'])
    if len(a)>=5 and any(x.isdigit() for x in a) and (not a.isdigit() or len(a)>=7):ids[a].append(sku)
def candidates(t):
    ws=words(t);seen=set()
    for k in range(len(ws)):
        a=''
        for v in ws[k:k+10]:
            a+=v
            if a in ids and len(ids[a])==1:seen.add(ids[a][0])
    return seen
def brand(r,t):
    b=key(r['brand']);return bool(b and b in key(t))
def exact(r,t):
    a=r['article']
    return re.search(r'(?<![a-zа-яё0-9])'+re.escape(a)+r'(?![a-zа-яё0-9]|[-/][a-z0-9])',t,re.I) is not None
def entries(mode):
    if mode=='lin':return {urljoin('https://www.liner.kz',u):t for u,t in read('ast2-lincatalog').items()}
    if mode=='white':
        out={}
        for f in w.glob('pav4-cat-*.json'):
            for u,v in json.loads(f.read_text(encoding='utf8')).items():out[u.replace('/pavlodar/offer/','/astana/offer/')]=v[0]
        return out
    f='ast2-segmap.html' if mode=='seg' else 'ast2-rash-map'
    return {u:urllib.parse.unquote(u.rstrip('/').split('/')[-1]) for u in re.findall('<loc>(.*?)</loc>',(w/f).read_text(encoding='utf8')) if ('/product/' if mode=='seg' else '/catalog/') in u}
def jobs(mode):
    out=[]
    for u,t in entries(mode).items():
        for s in candidates(t):
            r=items[s]
            if not brand(r,t):continue
            if mode in ('lin','white') and not exact(r,t):continue
            out.append((s,u))
    return out
def verify(mode,job):
    s,url=job;r=items[s]
    if mode=='white':url+='?city=astana'
    raw=(city_get(url) if mode=='white' else fetch(url)).decode('utf8','replace');d=html.fromstring(raw);title=clean(d.xpath('string(//h1)'))
    if not brand(r,title) or re.search(r'уцен|\bб/у\b|\bSN:',title,re.I):return
    if not exact(r,title):return
    if mode=='white':
        addrs=[txt(el[0]) for el in d.xpath('//*['+xclass('bxe-store-list')+']/div') if len(el) and re.search(r'г\.\s*Астана\s*,',txt(el[0]),re.I)]
        if not addrs:return
        amt=d.xpath('string((//*[normalize-space(text())="Цена в интернет-магазине"]/../*['+xclass('dotted-item__value')+'])[1])')
        price=int(re.sub(r'\D','',amt));note=addrs[0];seller='Белый Ветер'
    elif mode=='lin':
        data=re.search(r"data:\s*(\{'USE_STORE_PHONE'.*?\}),",raw)
        if not data:return
        pa=ast.literal_eval(data[1].replace(':true',':True').replace(':false',':False'))
        q=[(k+'[]' if isinstance(v,list) else k,a) for k,v in pa.items() for a in (v if isinstance(v,list) else [str(v)])]
        req=urllib.request.Request('https://www.liner.kz/ajax/productStoreAmount.php',data=urlencode(q).encode(),headers={'User-Agent':'Mozilla/5.0','Referer':url,'X-Requested-With':'XMLHttpRequest'})
        with urllib.request.urlopen(req,timeout=20) as rr:sb=rr.read()
        if not sb.strip():return
        sd=doc(sb);st=clean(' '.join(sd.xpath('//text()[not(ancestor::script or ancestor::style)]')))
        store=re.search(r'г\. Астана, (?:пр\.|ул\.) [А-Яа-я]+, \d+',st)
        if not store or not re.search('Мало|Много|Достаточно',st):return
        vals=d.xpath('//*[contains(concat(" ", normalize-space(@class), " "), " to-cart ") and @data-currency="KZT"]/@data-value')
        if not vals:return
        price=int(float(vals[0]));note=store[0];seller='Liner.kz'
    elif mode=='rash':
        els=[e for e in d.xpath('//*[@itemprop="price" and @content]') if 'Цена интернет-магазина' in clean(e.xpath('ancestor::div[3]')[0].text_content())]
        if not els:return
        price=int(float(els[0].get('content')));st=stock(d)
        if not re.search(r'(?:Торговый зал|Основной), Астана[^|]+\|[^|]+\| (?:Мало|Много|Достаточно)',st):return
        note='Астана, ул. Брусиловского, 5';seller='Rashodnik.kz'
    else:
        following=[clean(v) for v in d.xpath('//h1/following::text()[not(ancestor::style or ancestor::script)]') if v.strip()][:17]
        if not any('В наличии в Астане, на нашем складе' in v for v in following):return
        obj=next((v for j in d.xpath('//script[@type="application/ld+json"]/text()') if isinstance(v:=json.loads(j),dict) and v.get('@type')=='Product'),{})
        if obj.get('offers',{}).get('priceCurrency')!='KZT':return
        price=int(float(obj['offers']['price']));note='собственный склад в Астане';seller='SEGURO COMP'
    if price>0:return dict(sku=s,seller=seller,price=price,source=url,title=title,condition='В наличии · '+note)
def run(mode):
    if mode=='white':city_get('https://shop.kz/astana/offers/protsessory/')
    js=jobs(mode);print(mode,'candidates',len(js),flush=True)
    if mode in ('rash','seg'):
        # Spread detail checks across OVER categories before taking another SKU in the same group.
        from itertools import zip_longest
        by=defaultdict(list)
        for j in js:by[items[j[0]]['category']].append(j)
        js=[j for round_ in zip_longest(*by.values()) for j in round_ if j][:450]
    outfile=w/('ast3-'+('white-city' if mode=='white' else mode)+'.jsonl');done=set()
    if outfile.exists():done={tuple(json.loads(l)['job']) for l in outfile.read_text(encoding='utf8').splitlines()}
    def check(j):
        for attempt in range(2):
            try:return dict(job=j,offer=verify(mode,j))
            except (OSError,ValueError,KeyError,IndexError,TypeError) as e:
                if attempt:return dict(job=j,error=type(e).__name__)
    with concurrent.futures.ThreadPoolExecutor(5) as pool,outfile.open('a',encoding='utf8') as f:
        for v in pool.map(check,[j for j in js if j not in done]):
            f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush()
if __name__=='__main__':
    if sys.argv[1]=='counts':
        for m in ['lin','white','rash','seg']:print(m,len(jobs(m)))
    else:run(sys.argv[1])
