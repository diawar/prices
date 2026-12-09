import os
from collections import Counter
import csv
from decimal import Decimal as D, ROUND_FLOOR
import json
from pathlib import Path

w = Path(__file__).resolve().parent
m = json.loads((w/'extended-almaty-data.json').read_text(encoding='utf-8'))
counts = Counter()
rows = []
for p, a in zip(m['rows'], m['audit'], strict=True):
    assert p['id'] == a['id']
    seller = min((x for x in a['offers'] if x), key=lambda x: x['price'])
    b, c = D(str(a['club'])), D(str(seller['price']))
    diff = b-c
    counts['дороже' if diff>0 else 'дешевле' if diff<0 else 'равно'] += 1
    if diff <= 0:
        continue
    limit = (c / D(os.environ['HISTORICAL_FLOOR_FROM_SPECIAL'])).quantize(D('.01'),rounding=ROUND_FLOOR)
    pct = 100*diff/b
    counts['до 5%' if pct<=5 else '5–10%' if pct<=10 else 'более 10%'] += 1
    rows.append([p['group'],p['sku'],p['article'],p['name'],b,c,diff,pct.quantize(D('.01')),limit,seller['seller'],seller['source'],p['url']])
rows.sort(key=lambda row: -row[6])
path = w.parent/'outputs'/'Алматы — запас снижения priceBonus.csv'
with path.open('w',encoding='utf-8-sig',newline='') as f:
    wr=csv.writer(f,delimiter=';')
    wr.writerow(['Категория','SKU OVER','Артикул','Товар','Клубная OVER, ₸','Минимальная проверенная цена, ₸','Нужно снизить, ₸','Снижение от клубной цены, %','Максимальная priceSpecial для паритета по нижней границе, ₸','Продавец','Карточка продавца','Карточка OVER'])
    for row in rows:
        wr.writerow([format(x,'f').replace('.',',') if isinstance(x,D) else x for x in row])
with path.open(encoding='utf-8-sig') as f:
    assert len(list(csv.reader(f,delimiter=';')))==len(rows)+1
print(counts)
print([r[2:10] for r in rows if r[2]=='NT01N930E-512G-E4X'])
print(rows[0][2:10])
