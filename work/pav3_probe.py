import json, re, pathlib, urllib.request, urllib.parse, concurrent.futures
from lxml import html
w=pathlib.Path(__file__).parent
def fetch(url,payload=None,headers=None):
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0','Accept':'*/*',**(headers or {})},data=json.dumps(payload).encode() if payload else None)
    with urllib.request.urlopen(req,timeout=15) as r:return r.read()
def go(pair):
    k,url=pair
    try:
        data=fetch(url);(w/('pav3-'+k+'.html')).write_bytes(data)
        d=html.fromstring(data.decode('utf-8','replace'))
        t=[' '.join(v.split()) for v in d.xpath('//body//text()[not(ancestor::script or ancestor::style)]') if v.strip()]
        print(k,len(data),[(i,t[max(0,i-1):i+4]) for i,x in enumerate(t) if re.search('сегодня|ул[.] |остаток|нет в наличии|шт[.]|самовывоз|павлодар',x,re.I)][-19:],flush=True)
    except Exception as e:print(k,str(e),flush=True)
if __name__=='__main__':
    urls={'smart':'https://smartshop.kz/catalog/pavlodar/phone/1/95562','smartcontacts':'https://smartshop.kz/contacts','beeline':'https://shop.beeline.kz/ru/pavlodar/p/smartphones/apple-iphone-17-pro-max-256gb-cosmic-orange','fora':'https://fora.kz','firmarom':'https://firmarom.kz','kas':'https://kaspi.kz/shop/p/kingston-snv3s-1000g-1000-gb-123793481/?c=551010000','techplazac':'https://techplaza.kz/contact-us/','white':'https://shop.kz/pavlodar/offer/mysh-msi-versa-300-wireless-black-usb/'}
    with concurrent.futures.ThreadPoolExecutor(5) as pool:list(pool.map(go,urls.items()))
