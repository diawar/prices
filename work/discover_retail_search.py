import sys
import httpx
from bs4 import BeautifulSoup
from concurrent.futures import ThreadPoolExecutor

sites = ['https://greenprice.kz/', 'https://forcecom.kz/', 'https://www.apltech.kz/',
         'https://sauda24.kz/', 'https://arondite.kz/', 'https://arondite.kz/sitemap.xml', 'https://www.sulpak.kz/']


def find(url):
    try:
        r = httpx.get(url, follow_redirects=True, timeout=9)
        soup = BeautifulSoup(r.content, 'lxml')
        inputs = [(i.attrs, i.find_parent('form') and i.find_parent('form').attrs) for i in soup.find_all('input')
                  if any(w in ' '.join(str(v).lower() for v in i.attrs.values()) for w in ('поиск', 'search', 'мфу'))]
        return url, r.status_code, inputs[:6], r.text[:250] if 'sitemap' in url else ''
    except httpx.HTTPError:
        return url, 'unavailable'


sys.stdout.reconfigure(encoding='utf-8')
with ThreadPoolExecutor(max_workers=6) as pool:
    for row in pool.map(find, sites):
        print(row)
