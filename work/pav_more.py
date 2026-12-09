from pav_probe import w
import httpx
from concurrent.futures import ThreadPoolExecutor
from bs4 import BeautifulSoup
def run(entry):
    k,url=entry
    try:
        r=httpx.get(url,timeout=18,follow_redirects=True,headers={'User-Agent':'Mozilla/5.0'});(w/('pav-more-'+k)).write_bytes(r.content)
        doc=BeautifulSoup(r.content,'lxml');print(k,r.status_code,len(r.content),str(r.url),[t[:100] for t in doc.stripped_strings if 'Павлодар' in t][:6],flush=True)
    except Exception as e:print(k,e,flush=True)
links={'wc':'https://shop.kz/pavlodar/offer/mysh-msi-versa-300-wireless-black-usb/','m':'https://marex.kz','mc':'https://marex.kz/contacts','sm':'https://www.sulpak.kz/sitemap-products-ru.xml','wmap':'https://shop.kz/sitemapcity.xml','tc':'https://www.technodom.kz/pavlodar/p/myshka-provodnaya-usb-logitech-b100-black-61855'}
with ThreadPoolExecutor(5) as pool:list(pool.map(run,links.items()))
