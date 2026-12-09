from ast2_retail import rows,targets,w,json,re
from collections import Counter
def read(name):return json.loads((w/('ast2-'+name+'.json')).read_text(encoding='utf8'))
out={}
def add(o):
    i=o['i'];s=o['seller']
    if s in targets[i]:return
    if (i,s) not in out or o['price']<out[i,s]['price']:out[i,s]=o
for o in read('liner'):
    if 'г. Астана' not in o['stock'] or not re.search('Мало|Много|Достаточно',o['stock']):continue
    address=re.search(r'г\. Астана, (?:пр\.|ул\.) [А-Яа-я]+, \d+',o['stock'])[0]
    o['price']=int(o['price']);o['condition']='В наличии · '+address+' · цена на сайте';add(o)
for o in read('rash'):
    if o['i'] in {124,126,184,270} and re.search(r'(?:Торговый зал|Основной), Астана[^|]+\|[^|]+\| (?:Мало|Много|Достаточно)',o['stock']):
        o['condition']='В наличии · Астана, ул. Брусиловского, 5 · цена интернет-магазина';add(o)
for o in read('seguro'):add(o)
for o in read('kas'):
    s={'18430177':'Technodom','Sulpak':'Sulpak','BELVETER':'Белый Ветер'}.get(o['mid'],o['seller'])
    if s in targets[o['i']]:continue
    i=o['i']
    if i==275 and 'plus' in (o['title']+' '+o['offer_title']).lower():continue
    if i==126 and 'Basic' in o['offer_title']:continue
    if i==200 and o['seller_sku']!='MWTY3ZM/A':continue
    if i==131 and '1000r' in (o['title']+o['offer_title']).lower():continue
    o['seller']=s;add(o)
for o in read('td'):add(o)
data=list(out.values());(w/'ast2-final.json').write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
print('offers',len(data),'items',len(set(i for i,s in out)),'new multi',len(set(i for i,s in out if len(targets[i])==1)))
print(Counter(s for i,s in out));print('lower/equal/higher',Counter((rows[o['i']]['club']>o['price'])-(rows[o['i']]['club']<o['price']) for o in data))
