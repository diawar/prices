from pav_collect import *
from pav_extra_sul import lookup
known={o['i'] for f in ('pav-verified.json','pav-extra-sul.json') for o in json.loads((w/f).read_text(encoding='utf-8')) if o['seller']=='Sulpak'}
def run(entry):
    i,row=entry
    if i in known:return
    for u in lookup(row):
        r=get(u)
        if not r or '/pavlodar' not in str(r.url):continue
        d=BeautifulSoup(r.content,'lxml')
        if not d.h1:continue
        title=d.h1.get_text(' ',strip=True)
        if 'Павлодар' not in title or re.match('компьютер |системный блок|чехол|пленка',title,re.I):continue
        a=row['article']
        if not re.search(r'(?<![a-z0-9/-])'+re.escape(a)+r'(?![a-z0-9/-])',title,re.I):continue
        t=[' '.join(s.split()) for s in d.stripped_strings]
        if not any(s=='Под заказ' and any('Павлодар' in v for v in t[j+1:j+4]) for j,s in enumerate(t)) or 'Заказать в мой город' not in t:continue
        box=d.select_one('.product__price')
        if not box:continue
        price=int(re.sub(r'\D','',box.get_text(strip=True)) or 0)
        if price:return dict(i=i,price=price,seller='Sulpak',title=title,source=str(r.url),condition='Самовывоз под заказ · Павлодар, после подтверждения',stock_url='https://www.sulpak.kz/CustomerGuide')
if __name__=='__main__':
    with ThreadPoolExecutor(6) as pool:out=[o for o in pool.map(run,enumerate(rows)) if o]
    (w/'pav2-sulpak.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf-8')
    print(len(out))
