from pav4_white import w,base,get,read_doc,txt,xclass,full,matches
from pav3_probe import fetch
from urllib.parse import urlsplit
from lxml import html
import json,re,concurrent.futures
from openpyxl import load_workbook
def read(f):return json.loads((w/(f+'.json')).read_text(encoding='utf8'))
rows=read('extended-almaty-data')['rows']
def candidates():
    wb=load_workbook(w.parent/'outputs'/'OVER — цены в наличии в Павлодаре.xlsx',data_only=True)
    ids={(r.get('over_source') or r['url']):i for i,r in enumerate(rows)}
    opts=set()
    for s in wb:
        for row in list(s.rows)[8:]:
            b,e,f=row[1],row[4],row[5]
            if b.hyperlink and isinstance(e.value,(int,float)):i=ids[b.hyperlink.target]
            if f.hyperlink and isinstance(f.value,(int,float)):
                url=f.hyperlink.target
                if urlsplit(url).hostname=='shop.kz' and '/offer/' in url:opts.add((i,'white',url.split('?')[0]))
                if '/pavlodar/p/' in url and urlsplit(url).hostname=='www.technodom.kz':opts.add((i,'td',url.replace('/pavlodar/','/astana/')))
                if '/g/' in url and '/pavlodar' in url and urlsplit(url).hostname=='www.sulpak.kz':opts.add((i,'sul',url.replace('/pavlodar','/astana')))
    for id,entries in read('pav4-white-candidates').items():
        i=int(id)
        for url,t,p,src in entries:
            if i<26 and matches(i,rows[i],t) and 'sn:' not in t.lower():opts.add((i,'white',url))
    for o in read('pav3-direct'):
        if o['i']!=151 and o['mid']=='18430177':opts.add((o['i'],'td',o['source'].replace('/pavlodar/','/astana/')))
    wb.close();return sorted(opts)
def verify(job):
    i,src,url=job
    if src=='white':
        url+='?city=astana'
        d=read_doc(url)
        title=txt(d.xpath('//h1')[0]);blocks=d.xpath('//*['+xclass('bxe-store-list')+']/div')
        addrs=[txt(b[0]) for b in blocks if len(b) and re.search(r'г\.\s*Астана\s*,',txt(b[0]),re.I)]
        if not addrs or re.search(r'уцен|\bSN:',title,re.I):return
        amt=d.xpath('string((//*[normalize-space(text())="Цена в интернет-магазине"]/../*['+xclass('dotted-item__value')+'])[1])')
        if not re.sub(r'\D','',amt):return
        price=int(re.sub(r'\D','',amt));seller='Белый Ветер';note=addrs[0]
    else:
        d=html.fromstring(fetch(url).decode('utf8','replace'))
        if src=='td':
            pp=json.loads(d.xpath('string(//script[@id="__NEXT_DATA__"])'))['props']['pageProps']
            p=pp['initialState']['productInfoStore']['productInfo'];title=p['title'];price=int(p['price']);seller='Technodom'
            shops=[s for s in pp['stockPoints'] if re.search(r'(?:^|,\s*)Астана\s*,',s.get('address','')) and (s.get('stock') or 0)>0]
            if not shops or not p['isAvailable']:return
            note=shops[0]['address'].replace('Казахстан, ','')
        else:
            title=d.xpath('string(//h1)');seller='Sulpak'
            if 'в Астане' not in title:return
            words=' '.join(' '.join(d.xpath('//body//text()[not(ancestor::script or ancestor::style)]')).split())
            m=re.search(r'Есть в наличии в Астане в (\d+) магазин',words)
            if not m:return
            price=int(re.sub(r'\D','',d.xpath('string((//*['+xclass('product__price')+'])[1])')))
            note='магазинов в Астане: '+m[1]
    if price>0:return dict(i=i,seller=seller,price=price,source=url,title=title,condition='В наличии · '+note)
def run(job):
    for attempt in range(2):
        try:return verify(job)
        except (OSError,ValueError,KeyError,IndexError,TypeError):pass
if __name__=='__main__':
    get(base+'/astana/offers/protsessory/');jobs=candidates()
    with concurrent.futures.ThreadPoolExecutor(6) as pool:out=[o for o in pool.map(run,jobs) if o]
    (w/'astana-direct.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
    print(len(jobs),len(out),flush=True)
