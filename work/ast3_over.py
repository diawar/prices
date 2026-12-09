from ast3_search import items,fetch,clean,html,w,json,re,concurrent
from urllib.parse import urlsplit,urlencode
import sys,time,urllib.error
result=w/'ast3-overprices.jsonl'
prev=[json.loads(l) for l in result.read_text(encoding='utf8').splitlines()] if result.exists() else []
search='--search' in sys.argv
done={v['sku'] for v in prev if not search or v.get('club') or v.get('searched')}
if '--retry' in sys.argv:done={v['sku'] for v in prev if v.get('club')}
matched={v['sku'] for f in w.glob('ast3-*.jsonl') if f!=result for line in f.read_text(encoding='utf8').splitlines() if (v:=json.loads(line).get('offer'))}
def get(s):
    url=items[s]['url']
    if search:
        try:
            article=items[s]['article'];page='https://over-shop.kz/catalog/?'+urlencode({'type':'catalog','q':article})
            d=html.fromstring(fetch(page).decode('utf8','replace'))
            for a in d.xpath('//a[@href]'):
                if urlsplit(a.get('href')).path.rstrip('/')!=urlsplit(url).path.rstrip('/'):continue
                title=clean(a.text_content())
                if len(title)<8:continue
                for node in list(a.iterancestors())[:7]:
                    ts=[clean(t) for t in node.xpath('.//text()[not(ancestor::style or ancestor::script)]') if t.strip()]
                    if len(ts)>85:break
                    if ts.count('Клубная цена')!=1:continue
                    val=ts[ts.index('Клубная цена')+1].replace(' ','')
                    if val.isdigit() and int(val)>0:return dict(sku=s,club=int(val),title=title,price_source=page,searched=True)
        except (OSError,ValueError,IndexError):pass
        return dict(sku=s,searched=True)
    try:
        raw=fetch(url);d=html.fromstring(raw.decode('utf8','replace'))
        title=clean(d.xpath('string(//h1)'));ls=[clean(t) for t in d.xpath('//body//text()[not(ancestor::style or ancestor::script)]') if t.strip()]
        if title and title in ls and 'Клубная цена' in ls:
            ix=ls.index('Клубная цена',ls.index(title))
            v=ls[ix+1].replace(' ','').replace('₸','')
            if v.isdigit() and int(v)>0:return dict(sku=s,club=int(v),title=title)
    except urllib.error.HTTPError as e:
        if e.code==429:time.sleep(min(120,max(5,int(e.headers.get('Retry-After','15'))) if str(e.headers.get('Retry-After','15')).isdigit() else 15))
        return dict(sku=s,reason=str(e))
    except (ValueError,IndexError,OSError) as e:return dict(sku=s,reason=str(e))
    return dict(sku=s)
with concurrent.futures.ThreadPoolExecutor(4) as p,result.open('a',encoding='utf8') as f:
    found=0
    for v in p.map(get,sorted(matched-done)):
        found+=int('club' in v);f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush()
print('OVER cards',len(matched-done),found)
