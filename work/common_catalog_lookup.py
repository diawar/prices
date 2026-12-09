from common_check_club import rows,cities,w
from over_regional_cards import settings,req,up,html,base,json
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
refs={up.urlsplit(r['url']).path.rstrip('/'):r for r in rows}
def lookup(j):
    city,url=j;p=settings[city];found=[]
    try:
        q=req.Request(url,headers={'User-Agent':'Mozilla/5.0','Cookie':f"current_region={p['ID']}; current_location={p['LOCATION_ID']}"})
        with req.urlopen(q,timeout=18) as resp:d=html.fromstring(resp.read().decode('utf8','replace'))
        chooser=d.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," js_city_chooser ")]/span[1]/text()')
        assert {s.strip() for s in chooser if s.strip()}=={city},'город не подтверждён'
        for el in d.xpath('//*[@data-id and contains(concat(" ",normalize-space(@class)," ")," item-parent ")]'):
            paths=el.xpath('.//a[contains(concat(" ",normalize-space(@class)," ")," thumb ")]/@href')
            if not paths:continue
            key=up.urlsplit(paths[0]).path.rstrip('/')
            if key not in refs or el.get('data-id')!=key.rsplit('/',1)[-1]:continue
            words=[' '.join(t.split()) for t in el.xpath('.//text()[not(ancestor::script or ancestor::style)]') if t.strip()]
            if words.count('Клубная цена')!=1:continue
            val=words[words.index('Клубная цена')+1].replace(' ','')
            if val.isdigit() and int(val)>0:found.append(dict(sku=refs[key]['sku'],price=int(val),city=city,url=url))
        import re
        bounds=[int(a) for link in d.xpath('//a/@href') for a in re.findall(r'PAGEN_2=(\d+)',link)]
        return dict(city=city,url=url,results=found,pages=max(bounds or [1]))
    except Exception as e:return dict(city=city,url=url,issue=str(e)[:100])
if __name__=='__main__':
    complete=set()
    for l in (w/'common_recheck_club.jsonl').read_text(encoding='utf8').splitlines():
        v=json.loads(l)
        if v.get('price'):complete.add((v['city'],v['sku']))
    with (w/'common_catalog_lookup.jsonl').open('w',encoding='utf8') as f,ThreadPoolExecutor(3) as ex:
        for mode in ('category','article'):
            jobs=dict.fromkeys((c,r['url'].rstrip('/').rsplit('/',1)[0]+'/' if mode=='category' else base+'/catalog/?'+up.urlencode({'q':r['article'],'type':'catalog'})) for r in rows for c,v in zip(cities,r['city']) if not v['club'] and (c,r['sku']) not in complete)
            for v in ex.map(lookup,jobs):
                f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush()
                complete.update((x['city'],x['sku']) for x in v.get('results',[]))
