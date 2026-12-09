from ast2_retail import *
from pav4_td import url_list,keys
from collections import defaultdict
def catalogs():
    urls=defaultdict(set)
    for i,sellers in targets.items():
        if 'Technodom' in sellers:continue
        r=rows[i];a=compact(r['article']);keys1=keys(i,r) if i>=26 else {compact(r['article'].replace(' OEM','').split()[-1])}
        candidates=[]
        for u in url_list:
            slug=u.rsplit('/',1)[-1];ss=re.sub(r'[^a-z0-9]','',slug);hits=[x for x in keys1 if x in ss and len(x)>=4]
            if (len(a)>=4 and a in ss) or (hits and (r['brand'].lower() in slug or i<26)):
                candidates.append((a not in ss,-len(hits),u))
        for _,__,u in sorted(candidates)[:9]:urls[re.sub(r'/[^/]+/p/','/astana/p/',u)].add(i)
    return urls
def one(job):
    u,ids=job;d=doc(fetch(u));pp=json.loads(d.xpath('string(//script[@id="__NEXT_DATA__"])'))['props']['pageProps']
    p=pp['initialState']['productInfoStore']['productInfo'];ss=[s for s in pp['stockPoints'] if re.search(r'(^|,\s*)Астана\s*,',s.get('address','')) and (s.get('stock') or 0)>0]
    if not ss or not p['isAvailable']:return []
    attrs=[(a.get('title') or a.get('name'),str(a.get('value') or '')) for g in p.get('attributes',[]) for a in g.get('items',[])]
    t=p['title'];out=[]
    for i in ids:
        if not (m(i,t) or (i>=26 and any(compact(v)==compact(rows[i]['article']) for k,v in attrs))):continue
        out.append(dict(i=i,title=t,attrs=attrs,seller='Technodom',price=int(p['price']),source=u,condition='В наличии · '+ss[0]['address'].replace('Казахстан, ','')))
    return out
if __name__=='__main__':
    d=doc((w/'ast2-lin.html').read_bytes())
    for u in d.xpath('//link/@href'):
        if 'template_' in u and '.css' in u:
            s=dl(urljoin('https://www.liner.kz',u))
            print('price labels',[s[max(0,m.start()-50):m.end()+190] for m in re.finditer('aa5a94cc|f77673fe',s)][:10],flush=True)
    urls=catalogs();print('TD URLs',len(urls),flush=True)
    with concurrent.futures.ThreadPoolExecutor(5) as p:out=[o for xs in p.map(lambda e:checked(one,e),urls.items()) for o in xs]
    (w/'ast2-td.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf8');print('matches',len(out),flush=True)
