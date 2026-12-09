import sys
import httpx
from bs4 import BeautifulSoup
from bulk_retail import competitor, over_card, clean

sample = [
    ('A520M-HVS', 'ASRock', 'https://over-shop.kz/catalog/komplektuyushchie_pk/materinskie_platy/28145/', 'https://directshop.kz/products/asrock-a520m-hvs'),
    ('KF560C36BBE2K2-32', 'Kingston', 'https://over-shop.kz/catalog/komplektuyushchie_pk/operativnaya_pamyat/61183/', 'https://directshop.kz/products/kingston-ddr5-6000-kf560c36bbe2k2-32'),
]
sys.stdout.reconfigure(encoding='utf-8')
with httpx.Client(follow_redirects=True, timeout=10) as client:
    for article, brand, url, alt in sample:
        row = dict(article=article, brand=brand, url=url)
        print(article, competitor(client, row), over_card(client, row))
        for link in (url, alt):
            response = client.get(link)
            doc = BeautifulSoup(response.content, 'lxml')
            lines = [clean(line) for line in doc.stripped_strings]
            i = next((i for i, val in enumerate(lines) if val in ('Клубная цена', 'Наличие:')), -1)
            print(response.status_code, doc.h1, lines[i-12:i+14])
