from over_regional_cards import *
from openpyxl import load_workbook
from collections import Counter
from itertools import zip_longest
import time
src=w.parent/'outputs'/'OVER — сравнение цен по городам — Астана по каталогу.xlsx'
catalog=json.loads((w/'ast3-p1.json').read_text(encoding='utf8'))
old=json.loads((w/'extended-almaty-data.json').read_text(encoding='utf8'))['rows']
ids={r['url']:s for s,r in catalog.items()}
for r in old:
    if r.get('over_source'):ids[r['over_source']]=str(r['sku'])
def products(book):
    result={}
    for sh in book:
        rec={}
        for row in sh.iter_rows(min_row=9,max_col=5):
            b,e=row[1],row[4]
            if b.hyperlink and isinstance(e.value,(int,float)):
                s=ids[b.hyperlink.target];rec[s]=(b.row,e.value)
        result[sh.title]=rec
    return result
file=w/'over-city-audit.jsonl'
if __name__=='__main__':
    book=load_workbook(src,data_only=True);prods=products(book)
    prior=[json.loads(l) for l in file.read_text(encoding='utf8').splitlines()] if file.exists() else []
    have={(v['city'],v['sku']) for v in prior if v.get('price')}
    jobs=[(c,s,catalog[s]['url']) for row in zip_longest(*[[(c,s) for s in prods[c]] for c in ('Астана','Павлодар','Алматы')]) for t in row if t for c,s in [t] if (c,s) not in have]
    streak=0
    with file.open('a',encoding='utf8') as f,ThreadPoolExecutor(4) as pool:
        for start in range(0,len(jobs),12):
            batch=list(pool.map(price,jobs[start:start+12]))
            for v in batch:f.write(json.dumps(v,ensure_ascii=False)+'\n')
            f.flush()
            transient=sum(v.get('issue','').startswith(('HTTP Error 503','HTTP Error 429')) for v in batch)
            if transient>=len(batch)-1:
                streak+=1
                if streak==3:print('storefront unavailable; pausing direct requests',flush=True);break
                time.sleep(12*streak)
            else:streak=0
            if start%96==0:print(start,len(jobs),sum(bool(v.get('price')) for v in batch),flush=True)
