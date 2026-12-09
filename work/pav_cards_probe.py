from pav_probe import w
import httpx
from concurrent.futures import ThreadPoolExecutor
urls={'ss2':'https://www.sulpak.kz/Search?query=910-003357','ws':'https://shop.kz/search/?q=910-003357','wc':'https://shop.kz/offer/mysh-msi-versa-300-wireless-black-usb/','tm':'https://www.technodom.kz/server-sitemap.xml','sb':'https://www.sulpak.kz/g/miysh_logitech_b100_black/pavlodar'}
def run(it):
    k,url=it
    try:
        r=httpx.get(url,timeout=25,follow_redirects=True,headers={'User-Agent':'Mozilla/5.0'});(w/('pav-index-'+k)).write_bytes(r.content)
        print(k,r.status_code,len(r.content),r.url,flush=True)
    except Exception as e:print(k,e,flush=True)
with ThreadPoolExecutor(5) as pool:list(pool.map(run,urls.items()))
