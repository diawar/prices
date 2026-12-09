from common_catalog_lookup import *
from collections import defaultdict
from urllib.parse import urlsplit
old=[json.loads(l) for l in (w/'over-city-pages.jsonl').read_text(encoding='utf8').splitlines()]
prior={(v['job'][0],v['job'][1]):v['pages'] for v in old if v['job'][2]==1 and v['pages']}
todo=defaultdict(set)
for r in rows:
    path=urlsplit(r['url']).path.rstrip('/').rsplit('/',1)[0]+'/'
    for c,v in zip(cities,r['city']):
        if not v['club']:todo[c,path].add(r['sku'])
known={(v['city'],v['sku']) for v in map(json.loads,(w/'common_recheck_club.jsonl').read_text(encoding='utf8').splitlines()) if v.get('price')}
for line in (w/'common_catalog_lookup.jsonl').read_text(encoding='utf8').splitlines():
    known.update((v['city'],v['sku']) for v in json.loads(line).get('results',[]))
def write(v,f):
    f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush();known.update((x['city'],x['sku']) for x in v.get('results',[]))
if __name__=='__main__':
    with ThreadPoolExecutor(3) as ex,(w/'common_pages.jsonl').open('w',encoding='utf8') as f:
        for pg in range(2,120):
            jobs=[(c,base+cat+'?PAGEN_2='+str(pg)) for (c,cat),skus in todo.items() if prior.get((c,cat),2)>=pg and any((c,s) not in known for s in skus)]
            if not jobs:break
            for v in ex.map(lookup,jobs):
                write(v,f)
                if v.get('pages'): 
                    k=(v['city'],urlsplit(v['url']).path);prior[k]=max(prior.get(k,0),v['pages'])
