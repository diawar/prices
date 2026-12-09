from city_over_audit import products,load_workbook,src,price,w,catalog
from concurrent.futures import ThreadPoolExecutor
import json
src=next(src.parent.glob('*подтверждённым*.xlsx'))
jobs=[(city,s,catalog[s]['url']) for city,vs in products(load_workbook(src,data_only=True)).items() for s in vs]
out=w/'dec9-confirmed-club.jsonl'
with out.open('w',encoding='utf8') as f,ThreadPoolExecutor(2) as p:
    for start in range(0,len(jobs),12):
        batch=list(p.map(price,jobs[start:start+12]))
        for v in batch:f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush()
        if len(batch)>=5 and all(('503' in v.get('issue','') or '429' in v.get('issue','')) for v in batch):break
