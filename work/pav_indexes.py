from pav_probe import get,w
from concurrent.futures import ThreadPoolExecutor
from bs4 import BeautifulSoup
urls={'tr':'https://www.technodom.kz/robots.txt','tc':'https://www.technodom.kz/sitemap.xml','wh':'https://shop.kz/pavlodar/offers/myshi/','su':'https://www.sulpak.kz/Search?query=910-003357','techsearchjs':'https://www.technodom.kz/_next/static/chunks/pages/search-ccd94c28fe481c93.js'}
def run(it):
    k,url=it
    try:
        b,u=get(url);(w/('pav-index-'+k)).write_bytes(b)
        print(k,len(b),u, b[:300] if k in ('tr','tc') else '',flush=True)
    except OSError as e:print(k,e)
with ThreadPoolExecutor(5) as pool:list(pool.map(run,urls.items()))
