import json
import sys
from concurrent.futures import ThreadPoolExecutor

from read_retail_cards import read, pathlib


URLS = {
    'air_ispace': 'https://ispace.kz/product/iphone-air-256-gb-cernyi-mg2l4hx-a',
    'air_sauda': 'https://sauda24.kz/products/smartfon-apple-iphone-air-256gb-space-black-mg2l4hxa',
    'iphone_next': 'https://nextit.kz/product/smartfon-smartfon-apple-iphone-17-pro-max-12256gb-cosmic-orange-mfyn4hxa',
    'notebookpro': 'https://notebookpro.kz/catalog/noutbuki/biznes-noutbuki/noutbuk-asus-p1503cvay-s73654x-90nx0881-m04a60-15-6-fhd-1920x1080-intel-core-90nx0881-m04a60.html',
    'acer_sulpak': 'https://www.sulpak.kz/g/noutbuki-acer-aspire-lite-al15-53p-nxx3yer001-i585sun',
    'acer_direct': 'https://www.directshop.kz/products/acer-aspire-lite-al15-53p-nx-x3yer-001',
}
sys.stdout.reconfigure(encoding='utf-8')
with ThreadPoolExecutor(max_workers=6) as pool:
    data = dict(pool.map(read, URLS.items()))
pathlib.Path(__file__).with_name('extended_named_shops.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
for key, value in data.items():
    print(json.dumps([key,value.get('status'),value.get('url'),value.get('name'),(value.get('lines') or [])[:54]],ensure_ascii=False))
