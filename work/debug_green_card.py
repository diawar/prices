import sys
import httpx
from bs4 import BeautifulSoup
from bulk_retail import clean
from multi_green_lookup import lookup

sys.stdout.reconfigure(encoding='utf-8')
with httpx.Client(follow_redirects=True, timeout=8) as client:
    product = client.get('https://greenprice.kz/1-tb-ssd-disk-kingston-nv3-snv3s1000g-sinij/')
    doc = BeautifulSoup(product.content, 'lxml')
    r = [clean(x) for x in doc.stripped_strings]
    heading = doc.h1.get_text(' ', strip=True)
    at = next(i for i, x in enumerate(r) if x == clean(heading))
    print(heading, at, r[at:at+120])
    print(lookup(client, {'article': 'SNV3S/1000G', 'brand': 'Kingston'}))
