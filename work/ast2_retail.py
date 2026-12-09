from ast2_stock import rows,targets,norm,full,checked
from pav3_probe import *
from urllib.parse import urljoin,urlencode
import ast,sys
def clean(s):return ' '.join(s.split())
def compact(s):return norm(s).replace(' ','')
def doc(b):return html.fromstring(b.decode('utf8','replace'))
def dl(u):return fetch(u).decode('utf8','replace')
def m(i,t):
    r=rows[i];a=r['article']
    if i<26:
        return compact(a.replace(' OEM','').split()[-1]) in compact(t) and ('oem' in t.lower() or 'оем' in t.lower())
    return len(compact(a))>=4 and compact(a) in compact(t)
def run_liner():
    sample=doc((w/'ast2-lin.html').read_bytes())
    cats=sorted(set(u for u in sample.xpath('//a/@href') if re.match(r'^/catalog/(?:komplektuyushchie|periferiynye_ustroystva_i_aksessuary|setevoe_i_servernoe_oborudovanie|kompyutery_noutbuki_po)/[^/]+/$',u) and 'krosh' not in u))
    base='https://www.liner.kz'
    def cat(entry):
        u,n=entry;d=doc(fetch(urljoin(base,u)+'?PAGEN_1='+str(n)))
        rec={}
        for a in d.xpath('//a[@href]'):
            url=a.get('href')
            if re.fullmatch(re.escape(u)+r'\d+/',url):
                title=clean(a.text_content()) or a.get('title','') or a.xpath('string(.//img/@alt)')
                if len(title)>len(rec.get(url,'')):rec[url]=title
        pages=[int(v) for v in re.findall(r'PAGEN_1=(\d+)',html.tostring(d,encoding='unicode'))]
        return rec,max(pages or [1])
    cache=w/'ast2-lincatalog.json'
    if cache.exists():rec=json.loads(cache.read_text(encoding='utf8'))
    else:
        rec={};more=[]
        with concurrent.futures.ThreadPoolExecutor(6) as p:
            for u,v in zip(cats,p.map(lambda u:checked(cat,(u,1)),cats)):
                if v:rec.update(v[0]);more.extend((u,n) for n in range(2,min(12,v[1])+1))
            for v in p.map(lambda e:checked(cat,e),more):
                if v:rec.update(v[0])
        cache.write_text(json.dumps(rec,ensure_ascii=False),encoding='utf8')
    print('Liner catalog',len(rec),flush=True)
    jobs=[(i,url) for url,t in rec.items() for i in targets if m(i,t)]
    def offer(pair):
        i,u=pair;url=urljoin(base,u);raw=dl(url);d=html.fromstring(raw);t=clean(d.xpath('string(//h1)'))
        if not m(i,t):return []
        data=re.search(r"data:\s*(\{'USE_STORE_PHONE'.*?\}),",raw)
        if not data:return []
        params=ast.literal_eval(data[1].replace(':true',':True').replace(':false',':False'))
        p=[(k+'[]' if isinstance(v,list) else k,a) for k,v in params.items() for a in (v if isinstance(v,list) else [str(v)])]
        req=urllib.request.Request(base+'/ajax/productStoreAmount.php',data=urlencode(p).encode(),headers={'User-Agent':'Mozilla/5.0','Referer':url,'X-Requested-With':'XMLHttpRequest'})
        with urllib.request.urlopen(req,timeout=20) as rr:b=rr.read()
        (w/('ast2-linstock-'+u.strip('/').split('/')[-1]+'.html')).write_bytes(b)
        if len(b.strip())<5:return []
        sd=doc(b);txt=clean(' '.join(sd.xpath('//text()[not(ancestor::script or ancestor::style)]')))
        price=d.xpath('string(//*[@itemprop="price"]/@content)')
        pricebits=[clean(a.text_content())[:250] for a in d.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," price_matrix_wrapper ")]')][:2]
        return [dict(i=i,seller='Liner.kz',title=t,source=url,price=price,stock=txt[:1100],pricebits=pricebits)]
    with concurrent.futures.ThreadPoolExecutor(5) as pool:out=[o for os in pool.map(lambda e:checked(offer,e),jobs) for o in os]
    (w/'ast2-liner.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf8');print('Liner matches',len(jobs),len(out),flush=True)
def rash_assets():
    d=doc((w/'ast2-rash.html').read_bytes())
    links=[('js','https://rashodnik.kz'+s) for s in d.xpath('//script/@src') if '/template_' in s]+[('map','https://rashodnik.kz/sitemap-iblock-14.xml')]
    for k,s in links:
        b=fetch(s);(w/('ast2-rash-'+k)).write_bytes(b);print('rash',k,len(b),flush=True)
if __name__=='__main__':(run_liner if sys.argv[1]=='lin' else rash_assets)()
