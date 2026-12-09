from ast2_retail import *
urls=re.findall('<loc>(.*?)</loc>',(w/'ast2-rash-map').read_text(encoding='utf8'))
def stock(d):
    el=d.xpath('//*[@data-param-amount and @data-param-form_id="stores"]')
    if not el:return ''
    query={k[11:]:v for k,v in el[0].attrib.items() if k.startswith('data-param-')}
    url='https://rashodnik.kz/ajax/form.php?'+urlencode(query)
    sd=doc(fetch(url,headers={'X-Requested-With':'XMLHttpRequest'}))
    lines=[clean(t) for t in sd.xpath('//text()[not(ancestor::script or ancestor::style)]') if t.strip()]
    return ' | '.join(lines)
def verify(job):
    i,url=job;d=doc(fetch(url));t=clean(d.xpath('string(//h1)'));a=rows[i]['article']
    artvalues=d.xpath('//*[@itemprop="mpn" or @itemprop="model" or @itemprop="sku"]/@content')
    words=[clean(s) for s in d.xpath('//text()[not(ancestor::style or ancestor::script)]') if s.strip()]
    if not m(i,t) and not any(m(i,x) for x in artvalues+words if len(x)<190):return []
    elems=d.xpath('//*[@itemprop="price" and @content]')
    selected=[e for e in elems if 'Цена интернет-магазина' in clean(e.xpath('ancestor::div[3]')[0].text_content())]
    if not selected:return []
    price=int(float(selected[0].get('content')));s=stock(d)
    return [dict(i=i,seller='Rashodnik.kz',price=price,title=t,mpn=artvalues,source=url,stock=s,matched=next((x for x in words if len(x)<190 and m(i,x)),''))]
if __name__=='__main__':
    jobs=[]
    for i in targets:
        a=rows[i]['article'];key=compact(a.replace(' OEM','').split()[-1] if i<26 else a)
        for u in urls:
            slug=u.rstrip('/').split('/')[-1]
            if key in re.sub('[^a-z0-9]','',slug.lower()):jobs.append((i,u))
    print('rash',len(jobs),flush=True)
    with concurrent.futures.ThreadPoolExecutor(5) as p:out=[o for os in p.map(lambda e:checked(verify,e),jobs) for o in os]
    (w/'ast2-rash.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
    print('matches',len(out),flush=True)
