import os
from common_check_club import w,rows,cities,json
from collections import defaultdict, Counter
from decimal import Decimal as D
from urllib.parse import urlencode
def lines(name):
    f=w/(name+'.jsonl')
    return list(map(json.loads,f.read_text(encoding='utf8').splitlines())) if f.exists() else []
def load(name):return json.loads((w/(name+'.json')).read_text(encoding='utf8'))
club={};alternates=defaultdict(dict); market=defaultdict(list);attempts=defaultdict(list)
for v in lines('common_catalog_lookup')+lines('common_pages'):
    for hit in v.get('results',[]):alternates[hit['city'],hit['sku']][hit['price']]=hit
for k,vs in alternates.items():
    if len(vs)==1:club[k]=next(iter(vs.values()))
for v in lines('common_recheck_club')+lines('common_paced'):
    if v.get('price'):club[v['city'],v['sku']]=v
for v in lines('common_direct_check')+lines('common_white_more')+[x for l in lines('common_sulpak') for x in l.get('results',[])]:
    attempts[v['sku']].append(v)
# Reviewed seller offers: exact model on the seller's line and city pickup with stock.
valid_merchant_ids={'88943012':{'17200013401'},'88953769':{'17200024997'}}
for v in lines('common_stock_check')+lines('common_known_kas'):
    for x in v.get('offers',[]):
        if x['seller_sku'] in valid_merchant_ids.get(v['sku'],set()):
            market[v['sku']].append(dict(price=x['price'],seller=x['seller']+' (Kaspi)',url=x['source'],condition='Самовывоз в Павлодаре 09.12'))
for v in lines('common_local_shops')+lines('common_rom_more'):
    market[v['sku']].extend(v['results'])
from openpyxl import load_workbook
sheet=load_workbook(next((w.parent/'outputs').glob('*подтверждённым*.xlsx')),data_only=True)['Павлодар']
by_url={r['url']:r['sku'] for r in rows};previous=defaultdict(list);sku=None
for row in sheet.iter_rows(min_row=9,max_col=6):
    b,e,f=row[1],row[4],row[5]
    if b.hyperlink and e.value is not None:sku=by_url.get(b.hyperlink.target)
    if sku and f.hyperlink and 'под заказ' in str(b.value).lower():
        seller=f.number_format.split('₸ (',1)[-1].rsplit(')',1)[0]
        previous[sku].append((f.value,seller,str(b.value).removeprefix('Мин. · '),f.hyperlink.target))
cost=load('common_p1_cost');fresh=load('common_fresh_catalog');assert all(fresh[r['sku']]==r['url'] for r in rows)
fst={v['sku']:v for v in load('common_fst_cards') if 'Уточните наличие' in v['text']}
variants={'88928736':('17200021922','У Mechta.kz другая маркировка: SXS1000R/1000GA.'),'88920793':('17200010359','У Mechta.kz есть Brio 100 Off-White. Артикул 960-001617 у продавца не указан.'),'88949069':('17200020309','У Mechta.kz есть G PRO X SE. Артикул 981-001470 у продавца не указан.'),'88917838':('17200007309','У Mechta.kz есть белая G PRO X2. Артикул 981-001269 у продавца не указан.'),'88915123':('30000006832','У Mechta.kz есть G Pro Mechanical Gaming. Артикул 920-009393 у продавца не указан.'),'50651':('153149','У «Белого Ветра» в наличии Archer T3U Plus. Для сравнения нужен Archer T3U.')}
notes={}
for v in lines('common_stock_check'):
    s=v['sku']
    for x in v['offers']:
        if s in variants and x['seller_sku']==variants[s][0]:notes[s]=[variants[s][1],x['source']]
for s,v in fst.items():notes[s]=['FST указывает точный артикул. Статус в карточке — «Уточните наличие».',v['url']]
for r in rows:
    s=r['sku'];r['audit']=not all(c['club'] and c['comp'] for c in r['city'])
    for city,c in zip(cities,r['city']):
        c['oldClub']=c['club'];c['oldComp']=c['comp']
        if not c['club'] and (hit:=club.get((city,s))):
            c['club']=hit['price'];c['clubSource']=hit['url']
        if not c['comp'] and city=='Павлодар':
            if market[s]:
                best=min(market[s],key=lambda v:v['price']);c.update(comp=best['price'],url=best['url'],seller=best['seller'],stockonly=False,condition=best['condition'])
            else:
                # Link to an exact product that was checked even if its city stock was absent.
                matches=[v for v in attempts[s] if v.get('status')=='Нет местного остатка' and 'ravelin.kz' in v['url']]
                if matches:c['attemptLink']=matches[0]['url']
                else:c['attemptLink']='https://kaspi.kz/shop/search/?'+urlencode({'text':r['article'],'c':'551010000'})
                if previous[s]:
                    _,seller,note,link=min(previous[s]);c['oldOrder']=seller+' · '+note;c['attemptLink']=link
                if s in notes:c['checkNote'],c['checkURL']=notes[s]
        if c['club'] and c['comp'] and c['club']>c['comp'] and not c['reason']:
            p=cost[s];entry=next((v for v in p.get('cities') or [] if v.get('city')==city),{})
            buy=D(str(entry.get('purchase') or 0));upper=D(str(p['upper'] or 0))*D(os.environ['CEILING_FROM_LOAN']);marketprice=D(str(c['comp']))
            if not buy:c['reason']='Нет городской закупочной'
            elif buy*(D(os.environ['SPECIAL_FROM_COST']) * D(os.environ['FLOOR_FROM_SPECIAL']))>marketprice:c['reason']='Нижний порог выше конкурента'
            elif not upper:c['reason']='Верхний порог не подтверждён'
            elif buy*(D(os.environ['SPECIAL_FROM_COST']) * D(os.environ['FLOOR_FROM_SPECIAL']))>upper:c['reason']='Пороги конфликтуют, допустимой цены нет'
            elif marketprice<=upper:c['reason']='Можно сравняться точно'
            else:c['reason']='Можно стать дешевле, верхний порог ниже конкурента'
out=w/'common_city_updated.json';out.write_text(json.dumps(rows,ensure_ascii=False),encoding='utf8')
for i,city in enumerate(cities):
    cc=[r['city'][i] for r in rows];print(city,[sum(not c['oldClub'] for c in cc),sum(not c['oldClub'] and bool(c['club']) for c in cc),sum(not c['club'] for c in cc),sum(not c['oldComp'] and bool(c['comp']) for c in cc),sum(not c['comp'] for c in cc)])
print(Counter(sum(bool(c['club'] and c['comp']) for c in r['city']) for r in rows))
