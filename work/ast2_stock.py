from pav3_probe import *
import pav3_ks as lookup_service
import pav4_local as local
from pav3_ks_stock import exact,cpu_equal
from pav4_white import full,norm
rows=json.loads((w/'extended-almaty-data.json').read_text(encoding='utf8'))['rows']
targets={int(k):v for k,v in json.loads((w/'ast2-targets.json').read_text(encoding='utf8')).items()}
def checked(fn,entry):
    for attempt in range(2):
        try:return fn(entry)
        except Exception as e:
            if attempt:print('error',entry[0],str(e)[:90],flush=True)
    return []
def secure(entry):
    i,r=entry;art=r['article'];matches=[]
    for url,text in catalog:
        code=norm(art)
        cpu=norm(art.replace(' OEM',''))
        if (i<26 and (cpu in text or full(text,cpu.split()[-1]))) or full(text,code) or (len(code)>6 and code.replace(' ','') in text.replace(' ','')):
            matches.append(url)
    out=[]
    for url in matches[:12]:
        d=html.fromstring(fetch(url).decode('utf8','replace'))
        h=d.xpath('//h1')
        if not h:continue
        title=' '.join(h[0].text_content().split());props=[json.loads(s) for s in d.xpath('//script[@type="application/ld+json"]/text()')]
        obj=next((x for x in props if isinstance(x,dict) and x.get('@type')=='Product'),{})
        if not obj:continue
        desc=str(obj.get('description') or '')
        after=[t.strip() for t in h[0].xpath('following::text()[not(ancestor::style or ancestor::script)]') if t.strip()][:17]
        stock=next((t for t in after if 'В наличии в Астане, на нашем складе' in t),None)
        if not stock:continue
        price=int(float(obj['offers']['price']))
        if price<=0 or obj['offers']['priceCurrency']!='KZT':continue
        if not (exact(title,art) or full(title,art) or str(obj.get('mpn','')).casefold()==art.casefold() or (i<26 and full(title,art.replace(' OEM','')) and full(title,'OEM')) or exact(desc,art)):continue
        out.append(dict(i=i,seller='SEGURO COMP',title=title,price=price,source=url,condition='В наличии · собственный склад в Астане, самовывоз в день оплаты',mpn=obj.get('mpn')))
    return out
def kas(entry):
    i,row=entry;out=[]
    for o in local.scan(entry):
        art=row['article']
        if not (exact(o['title'],art) or exact(o['offer_title'],art) or (o.get('seller_sku') or '').casefold()==art.casefold() or cpu_equal(row,{'title':o['title']},{'title':o['offer_title']})):continue
        o['condition']=o['condition'].replace('Павлодар','Астана')
        assert 'c=710000000' in o['source']
        out.append(o)
    return out
if __name__=='__main__':
    import sys
    from functools import partial
    typ=sys.argv[1]
    lookup_service.city=local.city='710000000'
    catalog=[(u,norm(urllib.parse.unquote(u.rsplit('/',1)[-1]))) for u in re.findall(r'<loc>(https://kazpar.kz/product/[^<]+)</loc>',(w/'ast2-segmap.html').read_text(encoding='utf8'))]
    entries=[(i,rows[i]) for i in targets]
    out=[]
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        for n,res in enumerate(pool.map(partial(checked,secure if typ=='seguro' else kas),entries),1):
            out.extend(res)
            if n%25==0 or n==len(entries):print(n,len(out),flush=True)
    (w/('ast2-'+typ+'.json')).write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
