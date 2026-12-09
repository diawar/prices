from pathlib import Path
import csv,json,re
from collections import Counter
from openpyxl import load_workbook
w=Path(__file__).resolve().parent;o=w.parent/'outputs'
src=next(o.glob('*подтверждённым*.xlsx'))
def load(n):return json.loads((w/n).read_text(encoding='utf8'))
def readcsv(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.reader(f,delimiter=';'))[1:]
db=load('ast3-p1.json')
ids={v['url']:s for s,v in db.items()}
for v in load('extended-almaty-data.json')['rows']:ids[v.get('over_source') or v['url']]=v['sku']
threshold={(r[0],r[1]):r for r in readcsv(next(o.glob('Пороги*09.12*.csv')))}
reasons={(r[0],r[1]):r[10] for r in readcsv(next(o.glob('Где OVER дороже*.csv')))}
book=load_workbook(src,data_only=True);cities=['Алматы','Астана','Павлодар'];tabs={}
for city in cities:
    rows={};group=None
    for r in book[city].iter_rows(min_row=9,max_col=9):
        b,e,f=r[1],r[4],r[5]
        if b.hyperlink and e.value is not None:
            sku=ids[b.hyperlink.target];assert sku not in rows
            prod={'name':b.value,'group':group,'offers':[],'ineligible':0};rows[sku]=prod
        elif f.hyperlink and isinstance(f.value,(float,int)):
            note=str(b.value or '').casefold()
            if 'под заказ' in note or city=='Павлодар' and 'в наличии' not in note:
                prod['ineligible']+=1;continue
            seller=f.number_format.split('₸ (',1)[1].rsplit(')',1)[0];prod['offers'].append([f.value,seller,f.hyperlink.target])
        elif b.value and not e.value:group=b.value
    tabs[city]=rows
out=[]
common=set.intersection(*(set(r) for r in tabs.values()))
for s in common:
    p=db[s];row={'sku':s,'article':p['article'],'name':p['name'],'group':tabs['Алматы'][s]['group'],'url':p['url'],'city':[]}
    for c in cities:
        product=tabs[c][s];v=threshold.get((c,s));r=reasons.get((c,s))
        club=float(v[4].replace(',','.')) if v and v[4] else None
        best=min(product['offers'],default=[None,None,None])
        if v and club:
            assert best[0]==float(v[5].replace(',','.')),(s,c,best[0],v[5])
            assert (club>best[0])==bool(r)
        row['city'].append(dict(club=club,comp=best[0],seller=best[1],url=best[2],reason=r,stockonly=product['ineligible']>0 and not product['offers']))
    out.append(row)
out.sort(key=lambda v:(v['group'],v['name'],v['sku']))
(w/'common_city_data.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
print('total',len(out),'all_comp',sum(all(c['comp'] for c in v['city']) for v in out),'all_club',sum(all(c['club'] for c in v['city']) for v in out),'all_compare',sum(all(c['club'] and c['comp'] for c in v['city']) for v in out),'triple loss',[(v['sku'],v['article']) for v in out if all(c['reason'] for c in v['city'])])
print('group count',len(set(v['group'] for v in out)),'any loss',sum(any(c['reason'] for c in v['city']) for v in out))
