from common_rom_more import *
def inspect_one(s):
    r=rows[s];q=cues[s];seeds={}
    try:
        for term in dict.fromkeys([r['article'],q]):seeds.update(search(term))
        kept=[]
        for pid,lab in seeds.items():
            if r['article'].lower() in lab.lower() or q.lower() in lab.lower():kept.append([pid,lab])
        return dict(sku=s,kept=kept)
    except Exception as e:return dict(sku=s,issue=str(e))
with ThreadPoolExecutor(3) as ex:
    (w/'common_rom_hits.json').write_text(json.dumps(list(ex.map(inspect_one,rows)),ensure_ascii=False),encoding='utf8')
