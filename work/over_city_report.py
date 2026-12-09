from city_over_audit import *
from lxml import etree as E
from zipfile import ZipFile,ZIP_DEFLATED
from collections import defaultdict
import math
dest=w.parent/'outputs'/'OVER — сравнение по подтверждённым клубным ценам городов.xlsx'
confirmed={};conflict=set()
for f in ('over-city-listings','over-city-audit'):
    for l in (w/(f+'.jsonl')).read_text(encoding='utf8').splitlines():
        v=json.loads(l);k=(v['city'],v['sku'])
        if v.get('price'):
            if k in confirmed and confirmed[k]['price']!=v['price']:conflict.add(k)
            confirmed[k]=v
for k in conflict:confirmed.pop(k)
book=load_workbook(src,data_only=True);prods=products(book);counts={};changes={}
with ZipFile(src) as z:parts={k:z.read(k) for k in z.namelist()}
def tag(x):return '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'+x
def put(c,val,formula=None):
    for q in list(c):c.remove(q)
    c.set('t','n' if isinstance(val,(int,float)) else 'str')
    if formula:E.SubElement(c,tag('f')).text=formula
    E.SubElement(c,tag('v')).text=str(val)
for ix,sh in enumerate(book,1):
    city=sh.title;known=prods[city];k=f'xl/worksheets/sheet{ix}.xml';d=E.fromstring(parts[k])
    cells={el.get('r'):el for el in d.iter(tag('c'))}
    links={el.get('ref'):el for el in d.iter(tag('hyperlink'))}
    price_style=next(cells[sh.cell(n,5).coordinate].get('s') for n,_ in known.values() if '· P1' not in sh.cell(n,5).number_format)
    counts[city]=sum((city,s) in confirmed for s in known);changes[city]=0
    put(cells['B4'],f'Клубная цена OVER подтверждена при выборе города «{city}» для {counts[city]} из {len(known)} товаров.')
    put(cells['B5'],'8 декабря 2026 года. Цены за штуку, без доставки. Закупочная P1 — по складам Алматы.')
    put(cells['B6'],'Разница с продавцом рассчитана только при подтверждённой клубной цене. Зелёный — OVER дешевле, красный — дороже.')
    nodes={n:(s,oldprice) for s,(n,oldprice) in known.items()}
    for row in sh.iter_rows(min_row=9,max_col=9):
        r=row[1].row
        if r in nodes:
            s,oldprice=nodes[r];parent=r;v=confirmed.get((city,s));price=v['price'] if v else None;buy=row[2].value
            changes[city]+=int(bool(price) and price!=oldprice);c=cells['E'+str(r)];c.set('s',price_style)
            put(c,price if price else 'не подтверждена')
            put(cells['D'+str(r)],(price-buy)/buy if price and isinstance(buy,(int,float)) and buy else '',f'IFERROR(IF(COUNT(C{r},E{r})=2,(E{r}-C{r})/C{r},""),"")')
            label=('OVER, '+city+'. Источник: '+(v.get('listing') or v['url'])) if v else ('Городская цена OVER не подтверждена. Предыдущее значение для справки: '+str(oldprice)+' ₸.')
            links['B'+str(r)].set('tooltip',label[:250])
        elif row[5].hyperlink and isinstance(row[5].value,(int,float)):
            comp=row[5].value
            put(cells['H'+str(r)],price-comp if price else '',f'IF(COUNT(E{parent},F{r})=2,E{parent}-F{r},"")')
            put(cells['I'+str(r)],(price-comp)/comp if price and comp else '',f'IFERROR(IF(ISNUMBER(H{r}),H{r}/F{r},""),"")')
    for cf in d.iter(tag('conditionalFormatting')):
        ref=re.match(r'[A-Z]+\d+',cf.get('sqref'))[0]
        for rule in cf:
            op=rule.get('operator')
            if op in ('lessThan','greaterThan'):
                rule.set('type','expression');del rule.attrib['operator']
                rule.find(tag('formula')).text=f'AND(ISNUMBER({ref}),{ref}'+('<' if op=='lessThan' else '>')+'0)'
    parts[k]=E.tostring(d,encoding='UTF-8',xml_declaration=True)
with ZipFile(dest,'w',ZIP_DEFLATED) as out:
    for k,b in parts.items():out.writestr(k,b)
new=load_workbook(dest,data_only=True);form=load_workbook(dest)
for sh in new:
    assert sh.max_row==book[sh.title].max_row
    nodes={n:s for s,(n,_) in prods[sh.title].items()}
    for row in sh.iter_rows(min_row=9,max_col=9):
        r=row[1].row
        if r in nodes:
            s=nodes[r];price=confirmed.get((sh.title,s),{}).get('price')
            assert row[4].value==(price or 'не подтверждена')
        elif row[5].hyperlink:
            assert book[sh.title][row[5].coordinate].hyperlink.target==row[5].hyperlink.target
            if price:
                assert math.isclose(row[7].value,price-row[5].value,abs_tol=1e-6)
                assert math.isclose(row[8].value,(price-row[5].value)/row[5].value,abs_tol=1e-8)
            else:assert row[7].value in (None,'') and row[8].value in (None,'')
print('confirmed',counts,'changed',changes)
