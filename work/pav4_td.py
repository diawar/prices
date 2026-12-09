from pav4_white import missing,w,full,norm,concurrent,html,json,re
from pav3_probe import fetch
from lxml import etree
from collections import defaultdict
url_list=re.findall(r'<loc>([^<]+/p/[^<]+)</loc>',(w/'pav-map-T').read_text(encoding='utf-8-sig'))
def keys(i,r):
    if i<26:
        return {r['article'].split()[-2].lower()}
    parts=set(re.findall(r'[a-z0-9]+',r['title'].lower()))
    bad=r'^(?:\d+(?:gb|tb|hz|mm|w|kg|g)|(?:gddr|ddr|nvme|am|ryzen|rtx|ax|rgb|wi|i|lga)\d*|win\d+)$'
    return {v for v in parts if len(v)>=4 and re.search(r'\d',v) and re.search('[a-z]',v) and not re.fullmatch(bad,v)}
def options(i,r):
    codes=keys(i,r);art=re.sub(r'[^a-z0-9]','',r['article'].lower());v=[]
    for u in url_list:
        slug=u.rsplit('/',1)[-1];ss=re.sub(r'[^a-z0-9]','',slug)
        hits=[c for c in codes if c in ss]
        if (len(art)>=4 and art in ss) or (hits and (r['brand'].lower() in slug or i<26)):
            v.append((0 if art in ss else 1,-len(hits),u))
    return [u for a,b,u in sorted(v)[:7]]
def verify(url):
    try:
        d=html.fromstring(fetch(url).decode('utf8','replace'))
        pp=json.loads(d.xpath('string(//script[@id="__NEXT_DATA__"])'))['props']['pageProps']
        p=pp['initialState']['productInfoStore']['productInfo']
        shops=[s for s in pp['stockPoints'] if 'Павлодар' in s.get('address','') and (s.get('stock') or 0)>0]
        if not p['isAvailable'] or not shops:return
        attrs=[(a.get('title') or a.get('name'),a.get('value')) for g in p['attributes'] for a in g.get('items',[])]
        return p['title'],int(p['price']),shops[0]['address'],attrs
    except (ValueError,KeyError,TypeError, OSError):return
if __name__=='__main__':
    urls=defaultdict(set)
    for i,r in missing.items():
        for u in options(i,r):urls[u].add(i)
    out=[]
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        for u,res in zip(urls,pool.map(verify,urls)):
            if res:
                t,p,a,v=res
                for i in urls[u]:out.append(dict(i=i,title=t,seller='Technodom',price=p,condition='В наличии · '+a,source=u,attrs=v))
    (w/'pav4-td-candidates.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
    print(len(urls),len(out))
