import sys
from concurrent.futures import ThreadPoolExecutor

import httpx
from bs4 import BeautifulSoup


URLS = [
    'https://greenprice.kz/index.php?route=product/search&search=SNV3S%2F1000G',
    'https://greenprice.kz/index.php?route=product/search&search=910-002239',
    'https://www.sulpak.kz/Search?query=920-002522',
    'https://www.sulpak.kz/Search?query=727A9AA',
    'https://nextit.kz/',
]


def probe(url):
    try:
        r = httpx.get(url, follow_redirects=True, timeout=12)
        d = BeautifulSoup(r.content, 'lxml')
        forms = [(x.get('name'), x.get('placeholder'), x.find_parent('form') and x.find_parent('form').get('action')) for x in d.find_all('input') if any(t in str(x).lower() for t in ('search','поиск','найти'))]
        links = [(x.get_text(' ', strip=True)[:110], x.get('href')) for x in d.find_all('a', href=True) if any(t in (x.get_text(' ', strip=True)+' '+x['href']).casefold() for t in ('910-002239', '920-002522', '727a9aa', 'snv3s'))]
        return r.status_code, str(r.url), d.h1 and d.h1.get_text(' ', strip=True), forms[:8], links[:15]
    except httpx.TransportError:
        return url, 'unavailable'


sys.stdout.reconfigure(encoding='utf-8')
with ThreadPoolExecutor(max_workers=5) as workers:
    for result in workers.map(probe, URLS):
        print(result)
