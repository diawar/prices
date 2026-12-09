import pav3_ks as lookup_service
import pav3_ks_stock as stock
from concurrent.futures import ThreadPoolExecutor
import json
lookup_service.city=stock.city='710000000'
if __name__=='__main__':
    result=[]
    entries=[(i,r) for i,r in enumerate(stock.rows) if not stock.EXTRA or i<26 or 150<=i<262 or i>=290]
    with ThreadPoolExecutor(5) as pool:
        for n,group in enumerate(pool.map(stock.checked,entries),1):
            for o in group:
                assert 'c=710000000' in o['source']
                if o['i'] in (151,275):continue
                o['condition']='В наличии · Астана · самовывоз 8 декабря (Kaspi)'
                result.append(o)
            if n%50==0 or n==len(entries):
                print(n,len(result),flush=True)
                (stock.w/('astana-kas-extra.json' if stock.EXTRA else 'astana-kas.json')).write_text(json.dumps(result,ensure_ascii=False),encoding='utf8')
