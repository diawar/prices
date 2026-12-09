from pav_collect import *
from urllib.parse import urlencode
def lookup(r):
    u='https://www.sulpak.kz/Search?'+urlencode({'query':r['article']})
    res=get(u)
    if not res:return []
    if '/g/' in res.url.path:return ['https://www.sulpak.kz'+'/'.join(res.url.path.split('/')[:3])+'/pavlodar']
    d=BeautifulSoup(res.content,'lxml')
    items={}
    for a in d.select('a[href^="/g/"]'):
        t=a.get_text(' ',strip=True)
        if t and (compact(r['article']) in compact(t) or models(r)&tokens(t)):
            items['https://www.sulpak.kz'+'/'.join(a['href'].split('/')[:3])+'/pavlodar']=t
    return list(items)[:4]
if __name__=='__main__':
    cand=defaultdict(set)
    with ThreadPoolExecutor(7) as pool:
        for i,ls in enumerate(pool.map(lookup,rows)):
            for u in ls:cand[u].add(i)
    print('candidate cards',len(cand),flush=True)
    with ThreadPoolExecutor(6) as pool:result=[o for offers in pool.map(parse_candidate,cand.items()) for o in offers]
    print(len(result),flush=True)
    (w/'pav-extra-sul.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
