import os
from pathlib import Path
from decimal import Decimal as D
from collections import Counter,defaultdict
import csv,json,sys
sys.path.insert(0,str(Path(os.environ['TENDER_PROJECT'])/'src'))
from tender_search.core.p1_catalog import procurement_offers
w=Path(__file__).resolve().parent
o=w.parent/'outputs'
def num(s):return D(s.replace(',','.')) if s and s!='н/д' else None
def fmt(n):return format(n.quantize(D('.01')),'f').replace('.',',') if n is not None else ''
src={str(v['skuOver']):v for v in json.loads((w/'dec9-p1-thresholds.json').read_text(encoding='utf8'))}
with next(o.glob('Пороги*09.12.2026.csv')).open(encoding='utf-8-sig') as f:h,*rs=csv.reader(f,delimiter=';')
assert len(rs)==len({(r[0],r[1]) for r in rs})==129
def classify(m,lo,hi):
    if lo is None:return 'Нет городской закупочной'
    if m<lo:return 'Нижний порог выше конкурента'
    if lo>hi:return 'Пороги конфликтуют, допустимой цены нет'
    if m<=hi:return 'Можно сравняться точно'
    return 'Можно стать дешевле, верхний порог ниже конкурента'
res=[];stats=defaultdict(Counter);scenarios=defaultdict(Counter);base=defaultdict(Counter)
for r in rs:
    c,s,a=r[:3];market=num(r[5]);club=num(r[4]);base[c]['проверено']+=1
    if num(r[3])>market:base[c]['дороже 08.12']+=1
    if club<=market:continue
    m=src[s];p=next((p for p in m.get('overCityPrices') or [] if p['city']==c and p.get('purchase') and D(str(p['purchase']))>0),{})
    cost=D(str(p['purchase'])) if p else None;lower=cost*(D(os.environ['SPECIAL_FROM_COST']) * D(os.environ['FLOOR_FROM_SPECIAL'])) if cost else None
    upper=D(m['priceLoan'])*D(os.environ['CEILING_FROM_LOAN'])
    cl=classify(market,lower,upper);stats[c][cl]+=1
    if lower is not None and p.get('price'):
        assert classify(market,lower,D(str(p['price']))*D(os.environ['CEILING_FROM_LOAN']))==cl
    local=[v for v in procurement_offers(m)['offers'] if v['origin_city']==c]
    offer=min(local,key=lambda v:v['purchase_unit_gross'],default=None) if cost is None else None
    est=offer['purchase_unit_gross'] if offer else None
    scenario=classify(market,est*(D(os.environ['SPECIAL_FROM_COST']) * D(os.environ['FLOOR_FROM_SPECIAL'])) if est else lower,upper)
    scenarios[c][scenario]+=1
    res.append([c,s,a,fmt(club),fmt(market),fmt(club-market),r[6],fmt(cost),fmt(lower),fmt(upper),cl,offer['warehouse'] if offer else '',fmt(est),fmt(est*(D(os.environ['SPECIAL_FROM_COST']) * D(os.environ['FLOOR_FROM_SPECIAL']))) if est else '',scenario,r[-2],r[-1]])
out=o/'Где OVER дороже — причины по городам 09.12.2026.csv'
with out.open('w',encoding='utf-8-sig',newline='') as f:
    wr=csv.writer(f,delimiter=';');wr.writerow(['Город','SKU OVER','Артикул','Клубная OVER на 09.12','Минимум продавца из отчёта 08.12','OVER дороже на, ₸','Продавец','Городская закупочная P1','Нижний порог','Верхний порог priceLoan × коэффициент потолка','Вывод по городской закупочной P1','Склад для оценки при отсутствии закупочной','Доступная закупочная для оценки','Расчётный нижний порог по предложению склада','Вывод при использовании доступной закупочной','Карточка OVER','Карточка продавца']);wr.writerows(res)
with out.open(encoding='utf-8-sig') as f:assert len(list(csv.reader(f,delimiter=';')))==len(res)+1
for c in stats:
    print(c,dict(base[c]),dict(stats[c]),'с местной закупкой по складу',dict(scenarios[c]))
print('список для паритета или ниже:',[(r[0],r[2],r[3],r[4],r[9],r[10]) for r in res if r[10].startswith('Можно')])
