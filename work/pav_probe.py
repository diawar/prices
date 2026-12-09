import sys,re,json
from pathlib import Path
from urllib.request import Request,urlopen
from bs4 import BeautifulSoup
w=Path(__file__).resolve().parent
def get(url):
    req=Request(url,headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36','Accept-Language':'ru-RU,ru;q=0.9'})
    with urlopen(req,timeout=16) as r:return r.read(),r.geturl()
urls={'white':'https://shop.kz/price/','tech':'https://www.technodom.kz/pavlodar/p/klaviatura-myska-besprovodnye-usb-logitech-mk-163764','sul':'https://www.sulpak.kz/f/zhestkie_diski_hdd_i_ssd/pavlodar','smart':'https://smartshop.kz/catalog/pavlodar/home_equipment/336/82597','tecat':'https://www.technodom.kz/pavlodar/catalog/noutbuki-i-komp-jutery/komplektujuschie'}
def probe(pair):
    k,u=pair
    try:
        data,url=get(u)
        (w/f'pav-{k}.html').write_bytes(data)
        doc=BeautifulSoup(data,'html.parser')
        print(k,len(data),url,[(i,t[:100]) for i,t in enumerate(doc.stripped_strings) if re.search('Павлодар|Самовывоз|наличии|xls',t,re.I)][:20],flush=True)
    except Exception as e:print(k,str(e),flush=True)
if __name__=='__main__':
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(5) as pool:list(pool.map(probe,urls.items()))
