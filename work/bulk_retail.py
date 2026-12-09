import json
import pathlib
import re
import sys
import time
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from urllib.parse import urlencode

import httpx
from bs4 import BeautifulSoup


BASE = pathlib.Path(__file__).parent
SEARCH = 'https://directshop.kz/all-products?'
GROUPS_PER_ROUND = 18
TARGET_PER_GROUP = 8


def clean(value):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', str(value or ''))).strip()


def normalize(value):
    return clean(value).casefold().replace('оeм', 'oem').replace('оем', 'oem').replace('вох', 'box')


def has_article(text, article):
    # Require the complete article, including any version suffix.
    variants = [normalize(article)]
    if ' ' in variants[0]:
        variants.append(variants[0].replace(' ', '-'))
    for part in variants:
        pattern = r'(?<![a-zа-я0-9])' + re.escape(part) + r'(?![a-zа-я0-9]|[-/][a-zа-я0-9])'
        if re.search(pattern, normalize(text)):
            return True
    return False


def get(client, url):
    for attempt in range(2):
        try:
            response = client.get(url)
        except httpx.TransportError:
            if not attempt:
                continue
            raise
        if response.status_code in (429, 502, 503, 504) and not attempt:
            time.sleep(0.8)
            continue
        return response


def direct_card(response, row):
    doc = BeautifulSoup(response.content, 'lxml')
    h1 = doc.find('h1')
    if not h1 or '/products/' not in response.url.path:
        return None
    lines = [clean(line) for line in doc.stripped_strings]
    heading = h1.get_text(' ', strip=True)
    start = next((i for i, line in enumerate(lines) if clean(heading) == line), 0)
    main = lines[start:start + 48]
    fields = {main[i]: main[i + 1] for i in range(len(main) - 1) if main[i] in ('Артикул:', 'Бренд:', 'Наличие:')}
    brand = fields.get('Бренд:') or ''
    expected = clean(row.get('brand'))
    if expected and brand and normalize(expected) != normalize(brand) and normalize(expected) not in normalize(heading):
        return None
    if not any(has_article(value, row['article']) for value in (heading, fields.get('Артикул:'))):
        return None
    if fields.get('Наличие:') != 'В наличии' or not any('Самовывоз' in line or 'Доставка по Алматы' in line for line in main):
        return None
    vat = next((i for i, line in enumerate(main) if 'Цена указана с учётом НДС' in line), None)
    if vat is None or vat < 2 or main[vat - 1] != '₸':
        return None
    amount = main[vat - 2].replace(' ', '')
    if not amount.isdigit() or int(amount) <= 0:
        return None
    return dict(price=int(amount), seller='Directshop', source=str(response.url), comp_title=heading)


def competitor(client, row):
    query = row['article']
    response = get(client, SEARCH + urlencode({'keyword': query}))
    if response.status_code != 200:
        return None
    if '/products/' in response.url.path:
        return direct_card(response, row)
    doc = BeautifulSoup(response.content, 'lxml')
    links = dict.fromkeys(str(response.url.join(tag['href'])) for tag in doc.find_all('a', href=True)
                          if re.search(r'(?:^|/)products/', tag['href']) and has_article(tag.get_text(' ', strip=True), query))
    matches = []
    for url in list(links)[:4]:
        item = get(client, url)
        result = direct_card(item, row) if item.status_code == 200 else None
        if result:
            matches.append(result)
    return min(matches, key=lambda match: match['price']) if matches else None


def over_card(client, row):
    response = get(client, row['url'])
    if response.status_code != 200:
        return None
    doc = BeautifulSoup(response.content, 'lxml')
    heading = doc.find('h1')
    if not heading:
        return None
    lines = [clean(line) for line in doc.stripped_strings]
    price_index = next((i for i, line in enumerate(lines) if line == 'Клубная цена'), None)
    if price_index is None:
        return None
    words = lines[max(0, price_index - 15):price_index + 18]
    for i, line in enumerate(words[:-3]):
        if line != 'Клубная цена':
            continue
        amount = words[i + 1].replace(' ', '')
        stock = ' '.join(words[i + 2:i + 12])
        if amount.isdigit() and int(amount) > 0 and 'На складах' in stock and 'Нет в наличии' not in stock:
            return dict(club=int(amount), title=heading.get_text(' ', strip=True), hit='Хит' in words,
                        views=next((v for v in words if 'просмотров' in v), ''))
    return None


def main():
    base = json.loads((BASE / 'bulk_candidates.json').read_text(encoding='utf-8'))
    seed = json.loads((BASE / 'compare_p1_catalog.json').read_text(encoding='utf-8'))
    cache_path = BASE / 'bulk_matches_verified.json'
    cache_path.touch(exist_ok=True)
    matches = json.loads(cache_path.read_text(encoding='utf-8') or '[]')
    unchanged = {str(row['id']) for row in matches} | set(seed)
    used_articles = {(row['group'], normalize(row['article'])) for row in matches}
    tried_path = BASE / 'bulk_tried_verified.json'
    tried = set(json.loads(tried_path.read_text(encoding='utf-8'))) if tried_path.exists() else set()
    groups = defaultdict(list)
    for row in sorted(base, key=lambda row: -Decimal(row['local_stock'])):
        article = normalize(row['article'])
        if row['id'] in unchanged or row['id'] in tried or (row['group'], article) in used_articles or not any(ch.isdigit() for ch in article):
            continue
        groups[row['group']].append(row)
    group_limit = int(sys.argv[1]) if len(sys.argv) > 1 else GROUPS_PER_ROUND
    work = []
    for group, items in groups.items():
        brand_rank = defaultdict(int)
        ordered = []
        for row in items:
            brand_rank[row['brand']] += 1
            ordered.append((brand_rank[row['brand']], row))
        ordered.sort(key=lambda item: (max(item[0] - 4, 0), -Decimal(item[1]['local_stock'])))
        unique = set()
        for _, row in ordered:
            identity = normalize(row['article'])
            if identity in unique:
                continue
            unique.add(identity)
            work.append(row)
            if len(unique) >= group_limit:
                break
    print(f'Checking {len(work)} SKUs in {len(groups)} categories', flush=True)
    counts = defaultdict(int)
    for match in matches:
        counts[match['group']] += 1

    with httpx.Client(follow_redirects=True, timeout=8, limits=httpx.Limits(max_connections=12)) as client:
        def check(row):
            try:
                alternative = competitor(client, row)
                over = over_card(client, row) if alternative else None
                return row, ({**row, **over, **alternative} if alternative and over else None), True
            except httpx.TransportError:
                return row, None, False

        with ThreadPoolExecutor(max_workers=10) as pool:
            for index, (row, match, finished) in enumerate(pool.map(check, work), start=1):
                if finished:
                    tried.add(row['id'])
                if match:
                    matches.append(match)
                    counts[match['group']] += 1
                if index % 30 == 0 or index == len(work):
                    print(f'{index}/{len(work)}, verified: {len(matches)}', flush=True)
                    cache_path.write_text(json.dumps(matches, ensure_ascii=False), encoding='utf-8')
                    tried_path.write_text(json.dumps(sorted(tried)), encoding='utf-8')
    print(json.dumps(dict(counts), ensure_ascii=False))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
