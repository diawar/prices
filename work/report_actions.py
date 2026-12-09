from pathlib import Path
from collections import Counter
from statistics import median
from openpyxl import load_workbook
import re,json
w=Path(__file__).resolve().parent
book=load_workbook(next((w.parent/'outputs').glob('*подтверждённым*.xlsx')),data_only=True)
db=json.loads((w/'ast3-p1.json').read_text(encoding='utf8'))
sku_by_url={v['url']:s for s,v in db.items()}
for v in json.loads((w/'extended-almaty-data.json').read_text(encoding='utf8'))['rows']:
    sku_by_url[v.get('over_source') or v['url']]=v['sku']
allrows=[]
for sh in book:
    items=[];group=''
    for row in sh.iter_rows(min_row=9,max_col=9):
        b,c,e,f=[row[i] for i in [1,2,4,5]]
        if b.hyperlink and e.value is not None:
            item={'city':sh.title,'group':group,'sku':sku_by_url[b.hyperlink.target],'e':e.value,'c':c.value,'offers':[]};items.append(item)
        elif f.hyperlink and isinstance(f.value,(int,float)):
            item['offers'].append((f.value,f.number_format.split('₸ (',1)[-1].rsplit(')',1)[0],str(b.value or ''),f.hyperlink.target))
        elif b.value and not e.value and not f.value:group=b.value
    verified=[v for v in items if isinstance(v['e'],(int,float))]
    for subset in (['all','local'] if sh.title=='Павлодар' else ['all']):
        data=[]
        for v in verified:
            offers=[o for o in v['offers'] if subset=='all' or 'в наличии' in o[2].lower()]
            if not offers:continue
            p,s,note,url=min(offers,key=lambda o:o[0]);d=v['e']-p
            data.append({**v,'p':p,'s':s,'d':d,'pct':100*d/p,'after':(100*(p/v['c']-1)) if isinstance(v['c'],(float,int)) else None})
        lose=[a for a in data if a['d']>0]
        print(sh.title,subset,len(items),len(verified),len(data),Counter('дороже' if a['d']>0 else 'дешевле' if a['d']<0 else 'равно' for a in data), 'из дорогих паритет vs закупка:',Counter('плюс' if a['after'] and a['after']>0 else 'ноль' if a['after']==0 else 'минус' if a['after'] is not None else 'нд' for a in lose),'median excess',round(median(a['pct'] for a in lose),1))
        if sh.title!='Павлодар' or subset=='local':
            allrows.extend(data)
            print('loss groups',Counter(a['group'] for a in lose).most_common(4))
            for a in sorted(lose,key=lambda a:-a['d'])[:4]:
                print(a['sku'],db[a['sku']]['article'],a['e'],a['p'],a['s'],a['d'],a['c'],round(a['after'],1) if a['after'] is not None else None)
            print('negative',[(db[a['sku']]['article'],a['e'],a['p'],a['c']) for a in lose if a['after'] is not None and a['after']<=0][:5])
print('Ryzen',[(v['city'],v['e'],v['p'],v['c'],v['s']) for v in allrows if v['sku']=='88914886'])
print('special fields',[(p.name,sum(v.get('priceSpecial') is not None for v in json.loads(p.read_text(encoding='utf8')))) for p in (w/'bonus_source.json',w/'bonus_by_sku.json')])
