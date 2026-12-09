from common_check_club import rows,cities,w,price,time,json
seen={}
for l in (w/'common_recheck_club.jsonl').read_text(encoding='utf8').splitlines():
    v=json.loads(l)
    if v.get('price'):seen[v['city'],v['sku']]=1
for l in (w/'common_catalog_lookup.jsonl').read_text(encoding='utf8').splitlines():
    for v in json.loads(l).get('results',[]):seen[v['city'],v['sku']]=1
cache=w/'common_paced.jsonl'
past=list(map(json.loads,cache.read_text(encoding='utf8').splitlines())) if cache.exists() else []
seen.update({(v['city'],v['sku']):1 for v in past if v.get('price')})
failed={(v['city'],v['sku']) for v in past if not v.get('price')}
pending=[(c,r['sku'],r['url']) for r in rows for c,v in zip(cities,r['city']) if (c,r['sku']) not in seen and not v['club']]
pending.sort(key=lambda j:(j[0],j[1]) in failed)
with cache.open('a',encoding='utf8') as f:
    strikes=0;delay=2
    for job in pending:
        time.sleep(delay+strikes*9)
        v=price(job);f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush()
        strikes=strikes+1 if '503' in v.get('issue','') else 0
        if strikes:delay=6
        if strikes>=3:break
