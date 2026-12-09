from ast3_search import w,read,json
from openpyxl import load_workbook
from zipfile import ZipFile
from collections import Counter
from math import isclose
from urllib.parse import urlsplit
import sys
f=w/'ast3-staging.xlsx' if '--preview' in sys.argv else w.parent/'outputs'/'OVER — сравнение цен по городам.xlsx'
if '--catalog-copy' in sys.argv:f=w.parent/'outputs'/'OVER — сравнение цен по городам — Астана по каталогу.xlsx'
src=w/'ast3-before.xlsx';old=load_workbook(src,data_only=True);data=load_workbook(f,data_only=True);form=load_workbook(f)
assert old.sheetnames==data.sheetnames and data.active.title=='Астана'
with ZipFile(f) as z,ZipFile(src) as orig:
    assert z.testzip() is None
    for k in ('xl/worksheets/sheet1.xml','xl/worksheets/sheet2.xml','xl/worksheets/_rels/sheet1.xml.rels','xl/worksheets/_rels/sheet2.xml.rels'):assert z.read(k)==orig.read(k)
allrows=read('extended-almaty-data')['rows']
allids={p['url']:sku for sku,p in read('ast3-p1').items()}
for p in allrows:
    if p.get('over_source'):allids[p['over_source']]=p['sku']
def scan(sh,formsh=None):
    res={};category=None
    for row in sh.iter_rows(min_row=9,max_col=9):
        b,c,e,f=row[1],row[2],row[4],row[5]
        if e.value is not None and b.hyperlink:
            sku=allids[b.hyperlink.target];assert sku not in res
            res[sku]=dict(group=category,title=b.value,purchase=c.value,club=e.value,fmt=e.number_format,offers={});current=res[sku];parent=b.row
        elif f.hyperlink:
            url=f.hyperlink.target;assert url.startswith('https://')
            seller=f.number_format;price=f.value;club=current['club'];p1=current['purchase']
            assert seller not in current['offers'] and price>0
            current['offers'][seller]=(price,url)
            assert isclose(row[7].value,club-price,abs_tol=1e-5) and isclose(row[8].value,(club-price)/price,abs_tol=1e-8)
            if isinstance(p1,(int,float)):assert isclose(row[6].value,(price-p1)/p1,abs_tol=1e-8)
            if formsh:assert formsh[row[7].coordinate].value==f'=E{parent}-F{b.row}'
        elif b.value:category=b.value
    for v in res.values():
        prices=[p for p,u in v['offers'].values()];assert prices and prices==sorted(prices)
    return res
x=scan(old['Астана']);y=scan(data['Астана'],form['Астана']);new=set(y)-set(x);almaty={p['sku'] for p in allrows}
for s,v in x.items():
    q=y[s];assert (q['title'],q['club'],q['purchase'])==(v['title'],v['club'],v['purchase'])
    assert all(q['offers'][k]==o for k,o in v['offers'].items())
newpairs=[(s,p,url) for s,row in y.items() for k,(p,url) in row['offers'].items() if s not in x or k not in x[s]['offers']]
refs=read('ast3-reviewed')
for s,p,url in newpairs:
    assert any(o['price']==p and o['source']==url for o in refs[s]['offers'])
for s in new:
    assert y[s]['club']==refs[s]['club'] and ('· P1' in y[s]['fmt'])==(refs[s]['price_source']=='P1 · priceBonus')
print('new SKU',len(new),'outside Almaty',len(set(y)-almaty),'new offers',len(newpairs),'total',len(y),sum(len(v['offers']) for v in y.values()),'multi',sum(len(v['offers'])>1 for v in y.values()),'P1-only new',sum('· P1' in y[s]['fmt'] for s in new),'missing purchase',sum(not isinstance(y[s]['purchase'],(int,float)) for s in new))
print('new comparisons: OVER cheaper/equal/more',Counter('ниже' if y[s]['club']<p else 'выше' if y[s]['club']>p else 'равна' for s,p,url in newpairs))
print('new categories',Counter(y[s]['group'] for s in new).most_common(10))
