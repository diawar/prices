import os
import csv
import json
from collections import Counter
from decimal import Decimal as D
from pathlib import Path

w = Path(__file__).resolve().parent
load = lambda file: json.loads((w/file).read_text(encoding='utf-8'))
source = load('bonus_source.json')
idx = {str(r['skuOver']): r for r in source}
m = load('extended-almaty-data.json')
assert len(idx)==len(source)==len(m['rows']) and all(not r['isArchived'] for r in source)
counts, ratios = Counter(),Counter()
rows = []
for p,a in zip(m['rows'],m['audit'],strict=True):
    assert a['id']==p['id']
    r = idx[str(p['sku'])]
    b,l = D(str(r['priceBonus'])),D(str(r['priceLoan']))
    assert b>0 and l>0
    h=l*D(os.environ['CEILING_FROM_LOAN'])
    seller=min((x for x in a['offers'] if x),key=lambda x:x['price'])
    c=D(str(seller['price']))
    counts['above_limit']+=b>h
    counts['above_market']+=b>c
    counts['above_both']+= b>c and b>h
    counts['capped_parity']+=b>c and h<=c
    counts['capped_still_above']+=b>c and h>c
    counts['store_matches']+= b==D(str(a['club']))
    counts['near_95']+=abs(b-l*D('.95'))<=5
    ratios[round(100*(1-b/l),1)]+=1
    rows.append([p['group'],p['sku'],p['article'],b,l,h,b-h,round(100*(1-b/l),2),a['club'],c,max(b-c,0),min(h,b)-c,(c/D(os.environ['HISTORICAL_FLOOR_FROM_SPECIAL'])).quantize(D('.01'),rounding='ROUND_FLOOR'),seller['seller'],seller['source']])
print(counts, ratios.most_common(12))
print(next(r for r in rows if r[2]=='NT01N930E-512G-E4X'))
path=w.parent/'outputs'/'Алматы — проверка ограничения priceLoan.csv'
with path.open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.writer(f,delimiter=';')
    writer.writerow(['Категория','SKU OVER','Артикул','priceBonus P1, ₸','priceLoan P1, ₸','Потолок от priceLoan, ₸','priceBonus минус потолок, ₸','Фактическая скидка от priceLoan, %','Клубная на сайте из сравнения, ₸','Минимум проверенных предложений, ₸','Снижение до конкурента, ₸','Разница с конкурентом после применения только потолка, ₸','Максимальная priceSpecial для паритета по нижней границе, ₸','Продавец','Карточка продавца'])
    for row in rows: writer.writerow([format(v,'f').replace('.',',') if isinstance(v,D) else v for v in row])
