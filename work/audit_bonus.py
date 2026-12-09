import os
import csv
import json
from collections import Counter
from decimal import Decimal as D
from pathlib import Path

w = Path(__file__).resolve().parent
read = lambda name: json.loads((w / name).read_text(encoding='utf-8'))
market = read('extended-almaty-data.json')
source = read('bonus_by_sku.json')
def amount(value):
    return D(str(value)) if value is not None and D(str(value)) > 0 else None

def check(row):
    s, b, l = (amount(row.get(k)) for k in ('priceSpecial','priceBonus','priceLoan'))
    lo = s * D(os.environ['HISTORICAL_FLOOR_FROM_SPECIAL']) if s else None
    hi = l * D(os.environ['CEILING_FROM_LOAN']) if l else None
    if lo is None or hi is None:
        status = 'Нет базовой цены'
    elif lo > hi:
        status = 'Границы несовместимы'
    elif b is None:
        status = 'Нет priceBonus'
    elif b < lo:
        status = 'Ниже минимума'
    elif b > hi:
        status = 'Выше максимума'
    else:
        status = 'В диапазоне'
    return s, b, l, lo, hi, status

index = {str(row['skuOver']):row for row in source if not row['isArchived']}
assert len(index) == sum(not r['isArchived'] for r in source)
print('Active:', len(index), Counter(check(r)[-1] for r in index.values()))
counts, stats, variances = Counter(), Counter(), []
rows = []
for p, audit in zip(market['rows'], market['audit'], strict=True):
    assert p['id'] == audit['id']
    r = index.get(str(p['sku']), {})
    s,b,l,lo,hi,status = check(r)
    if not r:
        status = 'Нет активного SKU в P1'
    counts[status] += 1
    club = D(str(audit['club']))
    seller = min((x for x in audit['offers'] if x), key=lambda x:x['price'])
    comp = D(str(seller['price']))
    if b:
        stats['club_equal'] += club == b
        stats['bonus_above_market'] += b > comp
        stats['bonus_below_market'] += b < comp
        stats['bonus_equal_market'] += b == comp
    if lo and hi and lo <= hi:
        stats['valid_floor_above_market'] += lo > comp
        stats['can_match_or_beat'] += lo <= comp
    diff = lo-b if status=='Ниже минимума' else b-hi if status=='Выше максимума' else lo-hi if status=='Границы несовместимы' else D(0) if status=='В диапазоне' else None
    if diff:
        variances.append((diff,p['article'],status))
    reason='Недостаточно данных'
    if lo and hi and b:
        if b <= comp:
            reason='OVER уже на уровне конкурента или дешевле'
        elif lo > hi:
            reason='Границы несовместимы'
        elif comp < lo:
            reason='Нижняя граница мешает догнать'
        else:
            reason='Можно догнать или стать дешевле'
        stats[reason]+=1
        if b>comp:
            stats['floor_above_among_overpriced']+= lo>comp
            stats['both_conflict_and_floor_blocks']+=lo>hi and lo>comp
        stats['above_ceiling']+=b>hi
    rows.append([p['group'],p['sku'],p['article'],p['name'],s,l,b,lo,hi,status,diff,club,comp,seller['seller'],seller['source'],p['url'],reason,max(lo-comp,0) if lo else None,max(b-lo,0) if b and lo else None])
print('Almaty:',counts, stats, 'largest', sorted(variances,reverse=True)[:3])
for row in rows[:2]: print('example',row[:14])
print('Netac',next(row for row in rows if str(row[1])=='58593'))
header = ['Категория','SKU OVER','Артикул','Товар','priceSpecial, ₸','priceLoan, ₸','priceBonus, ₸','Минимум, ₸','Максимум, ₸','Проверка','Выход за границу или разрыв границ, ₸','Клубная на сайте OVER, ₸','Минимум проверенных продавцов, ₸','Продавец','Источник цены продавца','Карточка OVER']
with (w.parent/'outputs'/'Алматы — проверка priceBonus.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer = csv.writer(f,delimiter=';')
    writer.writerow(header+['Причина относительно проверенного рынка','Нижняя граница выше цены конкурента, ₸','Запас снижения до нижней границы, ₸'])
    writer.writerows([[format(x,'f').replace('.',',') if isinstance(x,D) else x for x in row] for row in rows])
