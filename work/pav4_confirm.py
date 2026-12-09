from pav4_white import *
from urllib.parse import quote
def check(item):
    url,indices=item
    for attempt in range(2):
        try:d=read_doc(url+'?city=pavlodar');break
        except Exception:
            if attempt:return []
    title=txt(d.xpath('//h1')[0]) if d.xpath('//h1') else ''
    if not title or re.search(r'уцен|витрин|\bSN\s*:',title,re.I):return []
    block=d.xpath('//*['+xclass('bxe-store-list')+']/div')
    addresses=[txt(b[0]) for b in block if len(b) and re.search(r'г\.\s*Павлодар\s*,',txt(b[0]),re.I)]
    if not addresses:return []
    attrs={}
    for el in d.xpath('//*['+xclass('dotted-item')+']'):
        key=el.xpath('./*['+xclass('dotted-item__title')+']');v=el.xpath('./*['+xclass('dotted-item__value')+']')
        if key and v:attrs[txt(key[0])]=txt(v[0])
    amt=re.sub(r'\D','',attrs.get('Цена в интернет-магазине',''))
    if not amt or int(amt)<=0:return []
    out=[]
    for i,(listed,caturl) in indices.items():
        art=missing[i]['article']
        fields={k:v for k,v in attrs.items() if k in ['UID товара','Модель','Партномер','Код производителя','Тип памяти','Цвет','Цветовое решение']}
        out.append(dict(i=i,seller='Белый Ветер',source=url+'?city=pavlodar',stock_url=caturl,title=title,price=int(amt),attrs=fields,addresses=addresses,condition='В наличии · '+' / '.join(a.replace('г. Павлодар, ','') for a in addresses)))
    return out
if __name__=='__main__':
    u=base+'/pavlodar/offers/protsessory/';get(u);get(u+'?ajax=y&instock=on',True)
    candidates=json.loads((w/'pav4-white-candidates.json').read_text(encoding='utf8'))
    selected={}
    for id,ls in candidates.items():
        i=int(id)
        for url,t,p,src in ls:
            if not re.search('уцен|витрин|\\bSN:',t,re.I):selected.setdefault(url,{})[i]=(p,src)
    with concurrent.futures.ThreadPoolExecutor(5) as pool:out=[o for group in pool.map(check,selected.items()) for o in group]
    (w/'pav4-white-details.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
    print('records',len(out))
