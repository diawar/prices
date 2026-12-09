from pav_collect import *
from urllib.parse import urlencode
def parse(d,url,row,i):
    if not d.h1:return
    t=[' '.join(v.split()) for v in d.stripped_strings]
    keys=[x.split(':',1)[1].strip() for x in t if x.startswith('Артикул:')]
    if row['article'].casefold() not in [key.casefold() for key in keys]:return
    if 'Самовывоз из нашего магазина' not in t or not any('Павлодар, ул. Естая' in x for x in t):return
    box=d.select_one('.price_box')
    if not box:return
    txt=' '.join(box.stripped_strings).lower()
    if 'купить' not in txt or 'нет в наличии' in txt:return
    stock='Самовывоз под заказ' if 'под заказ' in txt else 'В наличии' if 'в наличии' in txt else 'Самовывоз под заказ' if 'заказ' in txt else None
    if not stock:return
    val=box.select_one('.price_block .price') or box.select_one('.price_block')
    if val and (m:=re.fullmatch(r'\s*([\d\s]+)\s*тг\.?\s*',val.get_text(' ',strip=True),re.I)):
        return dict(i=i,title=d.h1.get_text(' ',strip=True),seller='AWP Company',source=url,price=int(''.join(m[1].split())),condition=stock+' · Павлодар, магазин AWP')
def run(entry):
    i,row=entry
    u='https://awp.kz/products?'+urlencode({'keyword':row['article']})
    r=get(u)
    if not r:return
    d=BeautifulSoup(r.content,'lxml')
    if r.url.path.startswith('/products/'):return parse(d,str(r.url),row,i)
    links={}
    for a in d.select('a[href]'):
        href=urljoin(str(r.url),a['href'])
        if urlsplit(href).hostname!='awp.kz' or not urlsplit(href).path.startswith('/products/'):continue
        title=a.get_text(' ',strip=True) or a.get('title') or ''
        if title:links[href]=compact(row['article']) in compact(title+' '+href)
    if len(links)>12:links={u:v for u,v in links.items() if v}
    for u in sorted(links,key=links.get,reverse=True)[:5]:
        r=get(u)
        if r and (o:=parse(BeautifulSoup(r.content,'lxml'),str(r.url),row,i)):return o
if __name__=='__main__':
    results=[]
    with ThreadPoolExecutor(6) as pool:
        for n,o in enumerate(pool.map(run,enumerate(rows)),1):
            if o:results.append(o)
            if n%50==0:print(n,len(results),flush=True)
    print(len(results),flush=True)
    (w/'pav-manual.json').write_text(json.dumps(results,ensure_ascii=False),encoding='utf-8')
