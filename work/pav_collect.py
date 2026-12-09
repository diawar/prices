import json,re,sys,html,threading
from pathlib import Path
from collections import Counter,defaultdict
from urllib.parse import urlsplit,unquote,urljoin
from concurrent.futures import ThreadPoolExecutor
from bs4 import BeautifulSoup
import httpx
w=Path(__file__).resolve().parent
rows=json.loads((w/'extended-almaty-data.json').read_text(encoding='utf-8'))['rows']
client=httpx.Client(timeout=14,follow_redirects=True,headers={'User-Agent':'Mozilla/5.0'})
def get(url):
    for _ in range(2):
        try:
            r=client.get(url);r.raise_for_status();return r
        except httpx.HTTPError:pass
def maps(key):return [html.unescape(x) for x in re.findall('<loc>(.*?)</loc>',(w/('pav-map-'+key)).read_text(encoding='utf-8-sig'))]
def compact(s):return re.sub('[^a-z0-9]','',unquote(s).lower())
def tokens(s):return set(re.findall(r'[a-z0-9]+',unquote(s).lower()))
def models(row):
    # Model tokens can help locate cards, but the complete article is checked on each card.
    return {t for t in tokens(row['title']) if 3<=len(t)<=24 and any(c.isalpha() for c in t) and any(c.isdigit() for c in t) and not re.fullmatch(r'\d+(gb|tb|mm|ghz|w|g|hz|mb|th|core)|ddr\d|[imr]\d|lga\d+',t)}
def collect_sulpak(url):
    r=get(url)
    if not r:return []
    d=BeautifulSoup(r.content,'lxml')
    return [(urljoin(url,a['href']),a.get_text(' ',strip=True)) for a in d.select('a[href*="/g/"]') if a.get_text(strip=True) and '/pavlodar' in a['href'] and not '/kz/' in a['href']]
def parse_candidate(args):
    url,ids=args;r=get(url)
    if not r or '/pavlodar' not in str(r.url):return []
    d=BeautifulSoup(r.content,'lxml')
    try:
        if 'technodom' in url:
            p=json.loads(d.select_one('#__NEXT_DATA__').string)['props']['pageProps']
            item=p['initialState']['productInfoStore']['productInfo']
            if not item['isAvailable']:return []
            shops=[x for x in p['stockPoints'] if 'Павлодар' in x['address'] and (x['stock']>0 or x.get('pickupTime'))]
            if not shops:return []
            local=[x for x in shops if x['stock']>0]
            shop=(local or shops)[0]
            condition=('В наличии' if local else 'Самовывоз под заказ '+shop['pickupTime'][:10])+' · '+shop['address']
            attrs=' '.join(str(a['value']) for g in item['attributes'] for a in g.get('items',[]))
            title=item['title']; fields=[title,attrs];price=int(item['price']); seller='Technodom'
        else:
            title=d.h1.get_text(' ',strip=True)
            if 'Павлодар' not in title:return []
            main=d.select_one('.product__price')
            price=int(re.sub(r'\D','',main.get_text(strip=True)))
            lines=[' '.join(t.split()) for t in d.stripped_strings]
            stock=next((s for i,s in enumerate(lines) if s=='Есть в наличии' and any('Павлодар' in t for t in lines[i+1:i+4])),None)
            if not stock:return []
            location=next((s for s in lines if 'Павлодар' in s and 'магазин' in s.lower() and len(s)<80),'в Павлодаре')
            condition='В наличии · '+location
            fields=[title]+[a.get_text(' ',strip=True) for a in d.select('[class*=characteristic], [class*=specification]') if len(a.get_text(strip=True))<800]
            seller='Sulpak'
        out=[]
        for i in ids:
            art=rows[i]['article'];pattern=r'(?<![a-z0-9])'+re.escape(art)+r'(?![a-z0-9/-])'
            if any(re.search(pattern,x,re.I) for x in fields) and price>0:
                out.append(dict(i=i,price=price,seller=seller,source=str(r.url),condition=condition,title=title))
        return out
    except (KeyError,AttributeError,StopIteration,TypeError,ValueError):return []
def main():
    corpus={u:'' for u in maps('T') if '/p/' in u}
    cats=[u for u in maps('S') if '/f/' in u and re.search('process|materinsk|videokart|operativ|nakopitel|zhestkie|kompyuter|blok[iy]_pit|kuleri|monitor|klaviatur|miys|mysh|akustich|garnitur|kamer|marshrut|router|adapter|kommut|noutbuk|smartfon|sotoviye|piylesos|pilesos|blend|elektricheskie_zub|feniy|smart_chas',u)]
    with ThreadPoolExecutor(7) as pool:
        for links in pool.map(collect_sulpak,cats):
            corpus.update(links)
    products={u:(compact(u+' '+t),tokens(u+' '+t)) for u,t in corpus.items()}
    candidates=defaultdict(set)
    for i,row in enumerate(rows):
        code=compact(row['article']); hints=models(row)
        for u,(s,ts) in products.items():
            if (len(code)>=4 and code in s) or (hints & ts and len(hints & ts)>=1 and compact(row.get('brand') or '!!!') in s and any(len(h)>=4 for h in hints&ts)):
                candidates[u].add(i)
    # Limit discovery by generic model tokens to the best candidates for each SKU.
    selected=defaultdict(set)
    for i,row in enumerate(rows):
        for u in sorted((u for u,ids in candidates.items() if i in ids),key=lambda u: (compact(row['article']) not in products[u][0],-len(models(row)&products[u][1])))[:10]:
            selected[u].add(i)
    print('category pages',len(cats),'regional cards',len(corpus),'candidates',len(selected),flush=True)
    result=[]
    with ThreadPoolExecutor(8) as pool:
        for n,offers in enumerate(pool.map(parse_candidate,selected.items()),1):
            result.extend(offers)
            if n%40==0:print(n,len(result),flush=True)
    (w/'pav-verified.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
    print(Counter(x['seller'] for x in result),len(set(x['i'] for x in result)),flush=True)
if __name__=='__main__':main()
