from over_regional_cards import price,w,json
from concurrent.futures import ThreadPoolExecutor
import time
rows=json.loads((w/'common_city_data.json').read_text(encoding='utf8'))
cities=['Алматы','Астана','Павлодар']
if __name__=='__main__':
    cache=w/'common_recheck_club.jsonl'
    prev=[json.loads(x) for x in cache.read_text(encoding='utf8').splitlines()] if cache.exists() else []
    have={(v['city'],v['sku']) for v in prev if v.get('price')}
    jobs=[(c,r['sku'],r['url']) for r in rows for c,p in zip(cities,r['city']) if not p['club'] and (c,r['sku']) not in have]
    with ThreadPoolExecutor(3) as pool,cache.open('a',encoding='utf8') as f:
        for i in range(0,len(jobs),12):
            batch=list(pool.map(price,jobs[i:i+12]))
            for v in batch:f.write(json.dumps(v,ensure_ascii=False)+'\n')
            f.flush()
            if sum('503' in v.get('issue','') or '429' in v.get('issue','') for v in batch)>=len(batch)-1:time.sleep(15)
    print('Проверено',len(jobs))
