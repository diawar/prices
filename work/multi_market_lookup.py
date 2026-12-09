import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import unquote, urlsplit

import httpx
from bs4 import BeautifulSoup

from bulk_retail import BASE, clean, competitor, get, has_article, normalize
from bulk_peripherals import search


def store_name(seller):
    return seller.split(' (')[0]


def arondite(client, row, listings):
    article = row['article']
    slug = re.sub(r'[^a-z0-9]+', '-', normalize(article)).strip('-')
    if len(slug) < 6:
        return None
    candidates = [url for name, url in listings if name.endswith('-' + slug)]
    for url in candidates[:3]:
        answer = get(client, url)
        if answer.status_code != 200:
            continue
        page = BeautifulSoup(answer.content, 'lxml')
        h1 = page.find('h1')
        if not h1:
            continue
        heading = h1.get_text(' ', strip=True)
        lines = [clean(v) for v in page.stripped_strings]
        at = next((i for i, v in enumerate(lines) if v == clean(heading)), -1)
        main = lines[at:at + 30] if at >= 0 else []
        if not ('В наличии' in main and 'В корзину' in main) or any('заказ от' in normalize(x) for x in main):
            continue
        part = next((x for x in main if x.startswith('Артикул:')), '')
        part_nearby = main[main.index(part) + 1] if part and main.index(part) < len(main) - 1 else ''
        if not any(has_article(x, article) for x in (heading, part, part_nearby)):
            continue
        amount = next((x for x in main if re.fullmatch(r'[0-9 ]+ ₸', x)), '')
        if amount:
            return dict(price=int(amount.split('₸')[0].replace(' ', '')), seller='Arondite', source=str(answer.url), comp_title=heading)
    return None


def main():
    rows = json.loads((BASE / 'bulk_report_data.json').read_text(encoding='utf-8'))['rows']
    out = BASE / 'multi_market_matches.json'
    matrix = {row['id']: {store_name(row['seller']): {key: row[key] for key in ('price', 'seller', 'source')}} for row in rows}
    if out.exists():
        for product, offers in json.loads(out.read_text(encoding='utf-8')).items():
            if product in matrix:
                matrix[product].update(offers)
    jobs = []
    with httpx.Client(follow_redirects=True, timeout=7, limits=httpx.Limits(max_connections=20)) as client:
        try:
            response = get(client, 'https://arondite.kz/sitemap.xml')
            root = ET.fromstring(response.content)
            pairs = [(unquote(urlsplit(t.text).path).removesuffix('.html'), t.text) for t in root.iter() if t.tag.endswith('}loc') and t.text and '/product-' in t.text]
        except (ET.ParseError, httpx.TransportError):
            pairs = []
        for row in rows:
            slug = re.sub(r'[^a-z0-9]+', '-', normalize(row['article'])).strip('-')
            for seller in ('Directshop', 'Forcecom', 'Sauda24', 'Arondite'):
                if seller in matrix[row['id']]:
                    continue
                if seller == 'Arondite' and (len(slug) < 6 or not any(name.endswith('-'+slug) for name, _ in pairs)):
                    continue
                jobs.append((row, seller))

        def check(job):
            row, seller = job
            try:
                if seller == 'Directshop':
                    offer = competitor(client, row)
                elif seller == 'Arondite':
                    offer = arondite(client, row, pairs)
                else:
                    offer = search(client, row, 'force' if seller == 'Forcecom' else 'sauda')
                return row['id'], seller, offer
            except (httpx.TransportError, httpx.InvalidURL):
                return row['id'], seller, None

        print(f'Checking {len(jobs)} product and retailer combinations', flush=True)
        with ThreadPoolExecutor(max_workers=16) as pool:
            futures = [pool.submit(check, job) for job in jobs]
            for i, future in enumerate(as_completed(futures), start=1):
                key, retailer, offer = future.result()
                if offer:
                    matrix[key][retailer] = offer
                if i % 45 == 0 or i == len(futures):
                    out.write_text(json.dumps(matrix, ensure_ascii=False), encoding='utf-8')
                    print(f'{i}/{len(futures)}, products with 2+ offers: {sum(len(r)>1 for r in matrix.values())}', flush=True)
    out.write_text(json.dumps(matrix, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(dict(Counter(offer for row in matrix.values() for offer in row)), ensure_ascii=False))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
