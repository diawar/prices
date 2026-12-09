from pav_collect import *
from urllib.parse import urlencode
def norm(t):return ' '.join(t.lower().split())
def verify(url,row,i):
    r=get(url)
    if not r:return
    d=BeautifulSoup(r.content,'lxml')
    if not d.h1:return
    title=d.h1.get_text(' ',strip=True)
    fields=d.select('.sc-product-info-item')
    model=next((f.get_text(' ',strip=True).split(':',1)[1].strip() for f in fields if f.get_text(' ',strip=True).startswith('Модель:')),None)
    if norm(model or '')!=norm(row['article']):return
    stock={}
    for x in d.select('.product-stock .stock-row'):
        s=' '.join(x.stripped_strings)
        m=re.search(r'(?:Склад\s+)?([^:]+):\s*(\d+)\s*шт',s,re.I)
        if m and int(m[2])>0:stock[m[1].strip()]=int(m[2])
    if not stock:return
    price=d.select_one('.sc-product-content .sc-module-price') or d.select_one('.sc-module-price-box .sc-module-price')
    if not price:return
    amt=re.fullmatch(r'([\d\s]+)\s*тг\.?',price.get_text(' ',strip=True),re.I)
    if not amt:return
    loc=next((s for s in stock if 'павлодар' in s.lower()),None)
    note='В наличии · Павлодар' if loc else 'Самовывоз под заказ · склад '+', '.join(stock)+'; срок уточнить'
    return dict(i=i,title=title,seller='Равелин Group',price=int(''.join(amt[1].split())),source=url,stock_url='https://ravelin.kz/delivery',condition=note)
if __name__=='__main__':
    import lxml.etree as ET
    tree=ET.parse(str(w/'pav2-rmap.html'))
    urls=[(v.findtext('{*}loc',''),v.findtext('.//{*}title','')) for v in tree.getroot()]
    indexed=[(u,compact(u+' '+t)) for u,t in urls if u]
    def run(entry):
        i,row=entry;key=compact(row['article'])
        options=[u for u,t in indexed if key and key in t][:5]
        for u in options:
            if o:=verify(u,row,i):return o
        r=get('https://ravelin.kz/search?'+urlencode({'search':row['article']}))
        if not r:return
        d=BeautifulSoup(r.content,'lxml')
        cards={a['href'].split('?')[0] for a in d.select('a.sc-module-title[href]')}
        for u in sorted(cards,key=lambda u:key not in compact(u))[:3]:
            if u not in options and (o:=verify(u,row,i)):return o
    out=[]
    with ThreadPoolExecutor(6) as pool:
        for n,o in enumerate(pool.map(run,enumerate(rows)),1):
            if o:out.append(o)
            if n%60==0:print(n,len(out),flush=True)
    (w/'pav2-ravelin.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf-8')
    print(len(out),flush=True)
