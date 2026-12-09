import json
import pathlib
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from check_p1_nvme import legacy, procurement_offers


BASE = pathlib.Path(__file__).parent
GROUPS = {
    'protsessory': 'Процессоры', 'videokarty': 'Видеокарты',
    'operativnaya_pamyat': 'Оперативная память', 'materinskie_platy': 'Материнские платы',
    'bloki_pitaniya': 'Блоки питания', 'korpusa': 'Корпуса',
    'okhlazhdenie_kompyutera': 'Охлаждение', 'ssd_m_2_nvme': 'NVMe SSD',
    'monitory': 'Мониторы', 'myshi': 'Мыши', 'klaviatury': 'Клавиатуры',
    'naushniki_i_garnitury': 'Гарнитуры и наушники', 'veb_kamery': 'Веб-камеры',
    'nabory_klaviatura_mysh': 'Комплекты клавиатура + мышь',
    'akusticheskie_sistemy': 'Акустика', 'vneshnie_hdd_ssd': 'Внешние накопители',
}


def feed_products():
    with urllib.request.urlopen('https://over-shop.kz/sku.xml', timeout=30) as response:
        feed = ET.parse(response).getroot()
    indexed = {}
    for item in feed:
        sku, url = (item.findtext(key, '').strip() for key in ('sku', 'url'))
        route = urllib.parse.urlsplit(url).path.strip('/').split('/')
        if len(route) < 4 or route[1] not in ('komplektuyushchie_pk', 'periferiya'):
            continue
        group = next((key for key in route[2:-1] if key in GROUPS), '')
        if group and sku and route[-1].isdigit():
            indexed[sku] = dict(id=route[-1], sku=sku, url=url, group=GROUPS[group])
    return indexed


def build_candidates(indexed):
    fetch = legacy['fetch']
    first = fetch(0, 500)
    pages = first['totalPages']
    scanned = 0
    shortlisted = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        for i, page in enumerate(pool.map(lambda n: first if n == 0 else fetch(n, 500), range(pages))):
            if (page['currentPage'], page['totalPages'], page['totalElements']) != (i, pages, first['totalElements']):
                raise ValueError('P1 catalog changed during the read')
            scanned += len(page['pageItems'])
            for product in page['pageItems']:
                sku = str(product.get('skuOver') or '').strip()
                if sku not in indexed or product.get('isArchived'):
                    continue
                article = str(product.get('article') or '').strip()
                if len(article) < 4:
                    continue
                offers = [r for r in procurement_offers(product)['offers'] if r['origin_city'] == 'Алматы']
                if not offers:
                    continue
                source = min(offers, key=lambda r: r['purchase_unit_gross'])
                shortlisted.append({**indexed[sku], 'article': article, 'name': product.get('name'),
                                    'brand': product.get('manufacturer'), 'purchase': source,
                                    'local_stock': sum(r['stock'] for r in offers)})
    if scanned != first['totalElements']:
        raise ValueError('Incomplete P1 catalog read')
    return shortlisted


def main():
    shortlisted = build_candidates(feed_products())
    (BASE / 'bulk_candidates.json').write_text(json.dumps(shortlisted, ensure_ascii=False, default=str), encoding='utf-8')
    print(json.dumps(Counter(r['group'] for r in shortlisted), ensure_ascii=False))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
