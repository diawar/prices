from common_direct_check import *
from urllib.parse import urlencode
from urllib.request import urlopen, Request
def search(s):
    r=rows[s];u='https://www.sulpak.kz/Search?'+urlencode({'query':r['article']})
    try:
        with urlopen(Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=15) as res:
            addr=res.url;d=html.fromstring(res.read().decode('utf8','replace'))
        urls=([addr] if '/g/' in addr else [])+[urljoin(addr,a) for a in d.xpath('//a[starts-with(@href,"/g/")]/@href')]
        urls=list(dict.fromkeys('/'.join(a.split('?')[0].split('/')[:5])+'/pavlodar' for a in urls))
        return dict(sku=s,results=[check((s,u)) for u in urls[:4]])
    except Exception as e:return dict(sku=s,issue=str(e)[:100])
with concurrent.futures.ThreadPoolExecutor(3) as ex,(w/'common_sulpak.jsonl').open('w',encoding='utf8') as f:
    for v in ex.map(search,rows):f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush()
