from common_stock_check import rows,w,json
from pav3_probe import fetch,html
from urllib.parse import urlencode,urljoin
from concurrent.futures import ThreadPoolExecutor
import re
def fst(s):
    a=rows[s]['article'];u='https://shop.fst.kz/index.php?'+urlencode({'route':'product/search','search':a})
    try:
        d=html.fromstring(fetch(u).decode('utf8','replace'));hits=[]
        for link in d.xpath('//*[@id="content"]//a[@href]'):
            title=' '.join(link.text_content().split())
            if a.casefold() in title.casefold():hits.append((title,urljoin(u,link.get('href'))))
        return dict(sku=s,hits=hits)
    except Exception as e:return dict(sku=s,issue=str(e)[:90])
with ThreadPoolExecutor(2) as ex,(w/'common_fst.jsonl').open('w',encoding='utf8') as f:
    for v in ex.map(fst,rows):f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush()
