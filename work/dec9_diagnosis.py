import os
import csv,json
from collections import Counter,defaultdict
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path
from openpyxl import load_workbook
w=Path(__file__).resolve().parent
books=w.parent/'outputs'
book=load_workbook(next(books.glob('*подтверждённым*.xlsx')),data_only=True)
def read(f):return json.loads((w/f).read_text(encoding='utf8'))
records={str(v['skuOver']):v for v in read('dec9-p1-thresholds.json')}
db=read('ast3-p1.json');ids={v['url']:s for s,v in db.items()}
for v in read('extended-almaty-data.json')['rows']:ids[v.get('over_source') or v['url']]=v['sku']
fresh={(v['city'],v['sku']):v['price'] for l in (w/'dec9-confirmed-club.jsonl').read_text(encoding='utf8').splitlines() if (v:=json.loads(l)).get('price')}
for c,v in read('dec9-7500f-site.json').items():
    if 'Клубная цена' in v:fresh[c,'88914886']=v['Клубная цена']
def cmp(x,y,tol):
    if x is None or y is None:return 'нет данных'
    return 'совпадает' if abs(x-y)<=tol else 'выше' if x>y else 'ниже'
labels=['Город','SKU OVER','Артикул','Клубная OVER 08.12','Клубная OVER 09.12','Минимум конкурента из отчёта 08.12','Продавец','Закупочная в отчёте (Алматы, 08.12)','Закупочная P1 города 09.12','priceSpecial расчёт по коэффициенту базы','Низ по коэффициенту минимума от priceSpecial','priceLoan P1 (SKU)','Верх по коэффициенту потолка от priceLoan P1','priceBonus P1 (SKU)','priceBonus против верхней границы SKU','Цена P1 города (overCityPrices.price)','Верх если базой служит цена города по коэффициенту потолка','Региональный диапазон при этой базе','Клубная 09.12 против нижней (±2,50 ₸)','Клубная 09.12 против условной верхней (±2,50 ₸)','Конкурент 08.12 ниже нижней по базе 09.12','Карточка OVER (выбрать город)','Источник конкурента']
rows=[];stockseen=set()
for sh in book:
    city=sh.title;products=[];m=None
    for rr in sh.iter_rows(min_row=9,max_col=9):
        b,c,e,f=rr[1],rr[2],rr[4],rr[5]
        if b.hyperlink and e.value is not None:
            m=None
            if isinstance(e.value,(int,float)):
                m=(ids[b.hyperlink.target],D(str(e.value)),c.value,[]);products.append(m)
        elif m and f.hyperlink and isinstance(f.value,(int,float)):
            if city=='Павлодар' and 'в наличии' not in str(b.value).lower():continue
            m[-1].append((D(str(f.value)),f.number_format.split('₸ (')[-1].rsplit(')',1)[0],f.hyperlink.target))
    for s,prev,pc,offers in products:
        r=records[s];l=D(r['priceLoan']);h=l*D(os.environ['CEILING_FROM_LOAN']);bp=D(r['priceBonus']);stockseen.add(s)
        geo=[p for p in (r.get('overCityPrices') or []) if p['city']==city];assert len(geo)<=1
        def geo_num(k):return D(str(geo[0][k])) if geo and geo[0].get(k) and D(str(geo[0][k]))>0 else None
        cost=geo_num('purchase');local=geo_num('price')
        special=cost*D(os.environ['SPECIAL_FROM_COST']) if cost else None;lo=special*D(os.environ['FLOOR_FROM_SPECIAL']) if special else None
        hi=local*D(os.environ['CEILING_FROM_LOAN']) if local else None
        market,seller,url=min(offers) if offers else (None,None,None)
        now=D(str(fresh[city,s])) if (city,s) in fresh else None
        rows.append([city,s,r['article'],prev,now,market,seller,pc,cost,special,lo,l,h,bp,cmp(bp,h,D('.005')),local,hi,'нет данных' if lo is None or hi is None else 'пустой' if lo>hi else 'допустимый',cmp(now,lo,D('2.5')),cmp(now,hi,D('2.5')),('да' if market<lo else 'нет') if market and lo else 'нет данных',db[s]['url'],url])
assert len(rows)==129 and len(stockseen)==len(records)==85 and all(v[5] for v in rows)
out=books/'Пороги клубной цены по SKU и городу — 09.12.2026.csv'
def format_cell(v):return format(v.quantize(D('.01'),rounding=ROUND_HALF_UP),'f').replace('.',',') if isinstance(v,D) else v
with out.open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.writer(f,delimiter=';');writer.writerow(labels);writer.writerows([format_cell(v) for v in row] for row in rows)
with out.open(encoding='utf-8-sig') as f:assert len(list(csv.reader(f,delimiter=';')))==130
print('regions',Counter(v[17] for v in rows),'fresh',sum(v[4] is not None for v in rows),'club vs low',Counter(v[18] for v in rows),'club vs local high',Counter(v[19] for v in rows))
print('loan SKU',Counter(cmp(D(r['priceBonus']),D(r['priceLoan'])*D(os.environ['CEILING_FROM_LOAN']),D('.005')) for r in records.values()))
print('parity losing, Dec8 market vs Dec9 club',Counter(v[20] for v in rows if v[4] and v[5] and v[4]>v[5]))
print('examples 7500F',[[v[i] for i in (0,4,5,8,10,12,13,15,16,17)] for v in rows if v[1]=='88914886'])
