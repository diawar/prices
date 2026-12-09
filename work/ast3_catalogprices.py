from ast3_search import *
from urllib.parse import urlsplit,urljoin
from collections import Counter
result=w/'ast3-overprices.jsonl'
found={v['sku'] for l in result.read_text(encoding='utf8').splitlines() if (v:=json.loads(l)).get('club')}
want={o['sku'] for f in w.glob('ast3-*.jsonl') if f!=result for l in f.read_text(encoding='utf8').splitlines() if (o:=json.loads(l).get('offer'))}
paths={urlsplit(items[s]['url']).path.rstrip('/'):s for s in want-found}
cats=Counter(path.rsplit('/',1)[0]+'/' for path in paths)
def scan(cat):
    u=urljoin('https://over-shop.kz',cat)
    try:d=doc(fetch(u))
    except OSError:return []
    out={}
    for el in d.xpath('//a[@href]'):
        p=urlsplit(el.get('href')).path.rstrip('/');s=paths.get(p)
        if not s or s in out:continue
        for ancestor in list(el.iterancestors())[:8]:
            ls=[clean(t) for t in ancestor.xpath('.//text()[not(ancestor::style or ancestor::script)]') if t.strip()]
            if len(ls)>130:break
            if ls.count('Клубная цена')!=1:continue
            urls={urlsplit(a).path.rstrip('/') for a in ancestor.xpath('.//a/@href') if re.search(r'/\d+/?$',urlsplit(a).path)}
            if urls!={p}:continue
            ind=ls.index('Клубная цена')
            if ind+1>=len(ls):continue
            value=ls[ind+1].replace(' ','');title=items[s]['name']
            if value.isdigit() and int(value)>0:out[s]=dict(sku=s,club=int(value),title=title,price_source=u)
            break
    return list(out.values())
with concurrent.futures.ThreadPoolExecutor(3) as pool,result.open('a',encoding='utf8') as f:
    n=0
    for xs in pool.map(scan,[cat for cat,num in cats.most_common() if num>=2]):
        for x in xs:f.write(json.dumps(x,ensure_ascii=False)+'\n');f.flush();n+=1
print('category prices',n,flush=True)
