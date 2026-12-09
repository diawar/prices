from ast3_search import *
from urllib.parse import unquote,quote
def check(j):
    s,u=j;r=items[s];u=quote(u,safe=':/%?=&')
    for attempt in range(2):
        try:
            d=doc(fetch(u));pp=json.loads(d.xpath('string(//script[@id="__NEXT_DATA__"])'))['props']['pageProps']
            p=pp['initialState']['productInfoStore']['productInfo'];t=p['title'];n=p.get('price')
            shops=[x for x in pp.get('stockPoints',[]) if re.search(r'(^|,\s*)Астана\s*,',x.get('address','')) and (x.get('stock') or 0)>0]
            fields=[str(a.get('value') or '') for g in p.get('attributes',[]) for a in g.get('items',[]) if any(z in str(a.get('title') or a.get('name') or '').casefold() for z in ('модель','производителя','партномер','артикул'))]
            o=None
            if shops and p.get('isAvailable') and n and brand(r,t) and (exact(r,t) or any(v.casefold()==r['article'].casefold() for v in fields)):
                o=dict(sku=s,seller='Technodom',title=t,price=int(n),source=u,condition='В наличии · '+shops[0]['address'].replace('Казахстан, ',''))
            return dict(job=j,offer=o)
        except (ValueError,OSError,KeyError,TypeError) as e:
            if attempt:return dict(job=j,error=type(e).__name__)
urls=re.findall('<loc>(.*?)</loc>',(w/'pav-map-T').read_text(encoding='utf-8-sig'))
js=[(s,u.replace('/pavlodar/p/','/astana/p/')) for u in urls if '/pavlodar/p/' in u for s in candidates(unquote(u.split('/')[-1])) if brand(items[s],u.split('/')[-1])]
print('Technodom',len(js),flush=True)
out=w/'ast3-td.jsonl'
done={tuple(json.loads(l)['job']) for l in out.read_text(encoding='utf8').splitlines()} if out.exists() else set()
with concurrent.futures.ThreadPoolExecutor(5) as pool,out.open('a',encoding='utf8') as f:
    for v in pool.map(check,[j for j in js if j not in done]):f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush()
