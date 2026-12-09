from pav_probe import w
from concurrent.futures import ThreadPoolExecutor
import httpx,re
from urllib.parse import urljoin
from bs4 import BeautifulSoup
def fetch(pair):
    k,u=pair
    r=httpx.get(u,timeout=35,follow_redirects=True,headers={'User-Agent':'Mozilla/5.0'})
    print(k,r.status_code,len(r.content),re.findall(r'<loc>(.*?)</loc>',r.text)[:5],flush=True)
    if r.status_code==200:(w/('pav-map-'+k)).write_bytes(r.content)
with ThreadPoolExecutor(4) as pool:list(pool.map(fetch,[('tech','https://www.technodom.kz/pavlodar/server-sitemap.xml'),('sul','https://www.sulpak.kz/sitemap.xml'),('white','https://shop.kz/robots.txt'),('sulr','https://www.sulpak.kz/robots.txt')]))
