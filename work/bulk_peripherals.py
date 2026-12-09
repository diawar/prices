import json
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from urllib.parse import urlencode

import httpx
from bs4 import BeautifulSoup

from bulk_retail import BASE, clean, get, has_article, normalize, over_card


FOCUS = {'Мыши', 'Клавиатуры', 'Веб-камеры', 'Акустика', 'Охлаждение',
         'Гарнитуры и наушники', 'Комплекты клавиатура + мышь'}


def product(response, row):
    doc = BeautifulSoup(response.content, 'lxml')
    h1 = doc.find('h1')
    if not h1:
        return None
    heading = h1.get_text(' ', strip=True)
    lines = [clean(t) for t in doc.stripped_strings]
    positions = [i for i, text in enumerate(lines) if text == clean(heading)]
    if not positions:
        return None
    main = lines[positions[0]:positions[0]+64]
    body_fields = [main[i+1] for i, t in enumerate(main[:-1]) if t in {'Артикул:', 'Артикул', 'Партномер:', 'Модель', 'MPN'}]
    if not any(has_article(t, row['article']) for t in [heading, *body_fields]):
        return None
    expected = normalize(row.get('brand'))
    if expected and expected not in normalize(heading):
        return None
    if any(t in {'Нет в наличии', 'Предзаказ', 'Под заказ'} for t in main[:42]):
        return None
    if 'forcecom.kz' in response.url.host:
        if not any(t == 'Есть в наличии' for t in main):
            return None
        price = doc.find('meta', itemprop='price')
        display = next((t for t in main if re.fullmatch(r'[0-9 ]+ ₸', t)), '')
        if not price or not price.get('content', '').isdigit() or not display:
            return None
        amount = int(price['content'])
        if int(display.split('₸')[0].replace(' ', '')) != amount:
            return None
        seller = 'Forcecom'
    else:
        if 'В наличии' not in main[:45] or 'Курьером по Алматы' not in main:
            return None
        amounts = [int(t.replace(' ', '')) for i, t in enumerate(main[:-1]) if re.fullmatch(r'[\d ]+', t) and main[i+1] == '₸']
        if not amounts:
            return None
        amount = amounts[0]
        seller = 'Sauda24'
    if amount < 1:
        return None
    return dict(price=amount, seller=seller, source=str(response.url), comp_title=heading)


def search(client, row, provider):
    key = row['article']
    if provider == 'force':
        link = 'https://forcecom.kz/catalog/?' + urlencode({'q': key})
        route = '/model/'
    else:
        link = 'https://sauda24.kz/all-products?' + urlencode({'keyword': key, 'search_discount_percent': 12})
        route = '/products/'
    resp = get(client, link)
    if resp.status_code != 200:
        return None
    if route in resp.url.path:
        return product(resp, row)
    doc = BeautifulSoup(resp.content, 'lxml')
    links = {}
    for a in doc.find_all('a', href=True):
        href = a['href'].strip()
        if route not in href or not has_article(a.get_text(' ', strip=True), key):
            continue
        try:
            URL = resp.url.join(href)
        except httpx.InvalidURL:
            continue
        if URL.host.removeprefix('www.') != resp.url.host.removeprefix('www.'):
            continue
        url = str(URL)
        links[url] = None
    for url in list(links)[:3]:
        card = get(client, url)
        if card.status_code == 200 and (offer := product(card, row)):
            return offer


def main():
    data = json.loads((BASE / 'bulk_candidates.json').read_text(encoding='utf-8'))
    seed = json.loads((BASE / 'compare_p1_catalog.json').read_text(encoding='utf-8'))
    out = BASE / 'bulk_matches_verified.json'
    matches = json.loads(out.read_text(encoding='utf-8') or '[]')
    used = set(seed) | {row['id'] for row in matches}
    groups = defaultdict(list)
    unique = set()
    for row in sorted(data, key=lambda r: -Decimal(r['local_stock'])):
        identity = row['group'], normalize(row['article'])
        if row['group'] not in FOCUS or row['id'] in used or identity in unique or not any(c.isdigit() for c in identity[1]):
            continue
        unique.add(identity)
        groups[row['group']].append(row)
    work = []
    for items in groups.values():
        ranks = Counter()
        queued = []
        for row in items:
            ranks[row['brand']] += 1
            queued.append((max(ranks[row['brand']]-5, 0), row))
        queued.sort(key=lambda r: (r[0], -Decimal(r[1]['local_stock'])))
        work.extend(row for _, row in queued[:18])

    def check(row):
        try:
            offer = search(client, row, 'force')
            if not offer:
                offer = search(client, row, 'sauda')
            if offer and (over := over_card(client, row)):
                return {**row, **over, **offer}
        except httpx.TransportError:
            return None

    extra = []
    with httpx.Client(follow_redirects=True, timeout=7, limits=httpx.Limits(max_connections=12)) as client:
        with ThreadPoolExecutor(max_workers=10) as executor:
            for i, row in enumerate(executor.map(check, work), start=1):
                if row:
                    extra.append(row)
                if i % 30 == 0 or i == len(work):
                    print(f'{i}/{len(work)}, extra: {len(extra)}', flush=True)
                    out.write_text(json.dumps(matches + extra, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(Counter(row['group'] for row in extra), ensure_ascii=False))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
