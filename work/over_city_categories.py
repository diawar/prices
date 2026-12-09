from city_over_audit import *
from collections import defaultdict
from urllib.error import HTTPError
from urllib.parse import urlsplit
book=load_workbook(src,data_only=True);rows=products(book)
wanted={c:{urlsplit(catalog[s]['url']).path.rstrip('/'):s for s in ss} for c,ss in rows.items()}
groups=defaultdict(Counter)
for c in wanted:
    for link in wanted[c]:groups[c][link.rsplit('/',1)[0]+'/']+=1
def category(job):
    c,cat,pg=job
    url=base+cat+('?PAGEN_2='+str(pg) if pg>1 else '')
    region=settings[c]
    if (c,cat,pg)==('Астана','/catalog/komplektuyushchie_pk/materinskie_platy/',1):
        b=(w/'over-city-catalog.html').read_bytes()
    else:
        q=req.Request(url,headers={'User-Agent':'Mozilla/5.0','Cookie':f"current_region={region['ID']}; current_location={region['LOCATION_ID']}"})
        try:
            with req.urlopen(q,timeout=20) as r:b=r.read()
        except OSError as e:return str(e),[],0
    d=html.fromstring(b.decode('utf8','replace'))
    cs=d.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," js_city_chooser ")]/span[1]/text()')
    if set(x.strip() for x in cs)!={c}:return 'wrong region',[],0
    got=[]
    for el in d.xpath('//*[@data-id and contains(concat(" ",normalize-space(@class)," ")," item-parent ")]'):
        a=el.xpath('.//a[contains(concat(" ",normalize-space(@class)," ")," thumb ")]/@href')
        if not a:continue
        path0=urlsplit(a[0]).path.rstrip('/');s=wanted[c].get(path0)
        if not s or el.get('data-id')!=path0.rsplit('/',1)[-1]:continue
        ts=[' '.join(t.split()) for t in el.xpath('.//text()[not(ancestor::script or ancestor::style)]') if t.strip()]
        if ts.count('Клубная цена')!=1:continue
        i=ts.index('Клубная цена')
        if i+1==len(ts):continue
        a=ts[i+1].replace(' ','')
        if a.isdigit() and int(a)>0:got.append(dict(city=c,sku=s,url=catalog[s]['url'],price=int(a),listing=url))
    pages=[int(m) for a in d.xpath('//a/@href') for m in re.findall(r'PAGEN_2=(\d+)',a)]
    return 'ok',got,max(pages or [1])
if __name__=='__main__':
    allcats=sorted([(c,k,1) for c in groups for k,n in groups[c].items() if n>=2],key=lambda j:-groups[j[0]][j[1]])
    output=w/'over-city-listings.jsonl';cache=w/'over-city-pages.jsonl'
    queued=set(allcats);seen=set()
    if cache.exists():
        for l in cache.read_text(encoding='utf8').splitlines():
            v=json.loads(l);j=tuple(v['job'])
            seen.add(j)
            if j[2]==1 and v['status']=='ok':
                for p in range(2,v['pages']+1):
                    k=(j[0],j[1],p)
                    if k not in queued:allcats.append(k);queued.add(k)
    if '--next' in sys.argv:
        allcats=[j for j in allcats if j[2]>1 and j not in seen]
        allcats.sort(key=lambda j:(j[2],-groups[j[0]][j[1]]))
    errors=0
    with output.open('a',encoding='utf8') as out,cache.open('a',encoding='utf8') as log,ThreadPoolExecutor(2) as pool:
        while allcats:
            batch=[j for j in allcats[:4] if j not in seen];allcats=allcats[4:]
            for job,(status,results,pages) in zip(batch,pool.map(category,batch)):
                log.write(json.dumps(dict(job=job,status=status,pages=pages),ensure_ascii=False)+'\n');log.flush()
                for item in results:out.write(json.dumps(item,ensure_ascii=False)+'\n')
                out.flush()
                if status=='ok' and job[2]==1:
                    allcats.extend((job[0],job[1],p) for p in range(2,pages+1) if (job[0],job[1],p) not in queued)
                if status=='ok':errors=0
                elif '503' in status or '429' in status:errors+=1
            if errors>=4:print('Temporary storefront error',flush=True);break
