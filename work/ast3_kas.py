from ast3_search import *
import pav4_local as local,pav3_ks as lookup
from itertools import zip_longest
local.city=lookup.city='710000000'
old={p['sku'] for p in read('extended-almaty-data')['rows']}
selected=defaultdict(lambda:defaultdict(list))
for s,r in items.items():
    root=r['url'].split('/')[4:6];a=r['article']
    if s in old or not r['brand'] or len(key(a))<5 or not any(c.isdigit() for c in a):continue
    if root==['noutbuki_i_kompyutery','noutbuki'] or root[0] in ('mobilnye_ustroystva','bytovaya_tekhnika'):
        selected[root[0]][r['brand']].append(s)
js=[]
for group,brands in selected.items():
    js.extend([s for xs in zip_longest(*[sorted(v, key=lambda s:-int(s)) for v in brands.values()]) for s in xs if s][:22])
def lookup_s(s):
    r=items[s];out=[]
    for o in local.scan((int(s),{**r,'title':r['name']})):
        if not (o['seller_sku'].casefold()==r['article'].casefold() if isinstance(o.get('seller_sku'),str) else False) and not exact(r,o['offer_title']) and not exact(r,o['title']):continue
        if not brand(r,o['title']+' '+o['offer_title']):continue
        if re.search(r'уцен|\bб/у\b|витринный образец',o['offer_title'],re.I):continue
        o.update(sku=s,title=o['offer_title'] or o['title'],condition=o['condition'].replace('Павлодар','Астана'),seller={'18430177':'Technodom','Sulpak':'Sulpak','BELVETER':'Белый Ветер'}.get(o['mid'],o['seller']))
        out.append(o)
    return out
def check(s):
    try:return dict(sku=s,offers=lookup_s(s))
    except (ValueError,OSError,TypeError,KeyError) as e:return dict(sku=s,error=type(e).__name__)
print('selected',len(js),flush=True)
with concurrent.futures.ThreadPoolExecutor(5) as pool,(w/'ast3-kas.jsonl').open('w',encoding='utf8') as f:
    for v in pool.map(check,js):
        for o in v.get('offers') or [None]:f.write(json.dumps(dict(job=[v['sku']],offer=o),ensure_ascii=False)+'\n')
        f.flush()
