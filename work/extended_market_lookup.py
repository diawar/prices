import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from decimal import Decimal
from urllib.parse import unquote, urlencode, urlsplit

import httpx
from bs4 import BeautifulSoup

from bulk_peripherals import search
from bulk_retail import BASE, clean, competitor, get, has_article, normalize, over_card
from multi_green_lookup import lookup as green_price
from multi_market_lookup import arondite


def over_from_search(client, row):
    key = row['article']
    expected = urlsplit(row['url']).path.rstrip('/')
    result = get(client, 'https://over-shop.kz/catalog/?' + urlencode({'type': 'catalog', 'q': key}))
    if result.status_code != 200:
        return None
    doc = BeautifulSoup(result.content, 'lxml')
    for anchor in doc.find_all('a', href=True):
        if urlsplit(anchor['href']).path.rstrip('/') != expected:
            continue
        title = anchor.get_text(' ', strip=True)
        if len(title) < 8 or not has_article(title, key):
            continue
        for parent in list(anchor.parents)[:7]:
            lines = [clean(x) for x in parent.stripped_strings]
            if len(lines) > 85:
                break
            if lines.count('Клубная цена') != 1:
                continue
            i = lines.index('Клубная цена')
            if i+1 >= len(lines):
                continue
            amount = lines[i+1].replace(' ', '')
            in_stock = 'На складах' in ' '.join(lines) and 'Нет в наличии' not in lines
            if amount.isdigit() and in_stock:
                return {'club': int(amount), 'title': title, 'hit': 'Хит' in lines, 'over_source': str(result.url)}


def sulpak_card(response, row):
    doc = BeautifulSoup(response.content, 'lxml')
    heading_element = doc.find('h1')
    if not heading_element:
        return None
    heading = heading_element.get_text(' ', strip=True)
    brand = normalize(row.get('brand'))
    if brand and brand not in normalize(heading):
        return None
    lines = [clean(text) for text in doc.stripped_strings]
    start = next((idx for idx, line in enumerate(lines) if line == clean(heading)), None)
    if start is None:
        return None
    section = lines[start:start + 165]
    if not has_article(heading, row['article']) and not any(has_article(line, row['article']) for line in section[1:65] if len(line) < 165):
        return None
    stock = next((i for i, text in enumerate(section[:55]) if text == 'Есть в наличии'), None)
    if stock is None or not any('Алматы' in line for line in section[max(0,stock-3):stock + 7]):
        return None
    stop = next((i for i in range(stock + 1, min(stock + 34, len(section))) if section[i] in ('Купить', 'В корзину')),
                None)
    if stop is None:
        return None
    prices = [int(value.split('₸')[0].replace(' ', '')) for value in section[stock:stop] if re.fullmatch(r'[0-9 ]+ ₸', value)]
    if not prices or min(prices) < 1:
        return None
    return {'seller': 'Sulpak', 'price': min(prices), 'source': str(response.url), 'comp_title': heading}


def sulpak(client, row):
    target = get(client, 'https://www.sulpak.kz/Search?' + urlencode({'query': row['article']}))
    if target.status_code != 200:
        return None
    if target.url.path.startswith('/g/'):
        return sulpak_card(target, row)
    doc = BeautifulSoup(target.content, 'lxml')
    links = {}
    brand = normalize(row.get('brand'))
    for tag in doc.find_all('a', href=True):
        href = tag['href'].strip()
        if not href.startswith(('/g/', 'https://www.sulpak.kz/g/')):
            continue
        title = tag.get_text(' ', strip=True) or tag.get('title') or ''
        if has_article(title, row['article']) or (brand and brand in normalize(title)):
            try:
                url = str(target.url.join(href))
            except httpx.InvalidURL:
                continue
            links[url] = has_article(title, row['article']) or links.get(url, False)
    for url, _ in sorted(links.items(), key=lambda entry: -int(entry[1]))[:5]:
        response = get(client, url)
        if response.status_code == 200 and (offer := sulpak_card(response, row)):
            return offer


def core_model(row):
    title = normalize(row['name'])
    group = row['group']
    if group == 'Мобильные устройства':
        return bool(re.search(r'^(?:смартфон|мобильный телефон|сотовый телефон|кнопочный телефон|планшет|смарт[ -]?часы|умные часы|фитнес[ -]?браслет|электронная книга)', title))
    if group == 'Сетевое оборудование':
        return bool(re.search(r'^(?:маршрутизатор|роутер|коммутатор|wifi[ -]система|wi-fi[ -]система|mesh[ -]система|точка доступа|беспроводная точка доступа|wi-fi адаптер|беспроводной адаптер|репитер|усилитель сигнала|poe-инжектор)', title))
    if group == 'Бытовая техника':
        return not bool(re.search(r'^(?:внутренний блок|наружный блок|интерактивная доска|запасн|фильтр |насадка )', title))
    return True


def candidates(rows, limit):
    groups = defaultdict(list)
    for row in sorted(rows, key=lambda r: -Decimal(r['local_stock'])):
        if core_model(row):
            groups[row['group']].append(row)
    queue = []
    for group, products in groups.items():
        sub_rank, brand_rank = Counter(), Counter()
        many_sections = len({r['subcategory'] for r in products}) > 2
        ranked, seen = [], set()
        for row in products:
            key = normalize(row['article'])
            if key in seen or len(key) < 5 or not any(ch.isdigit() for ch in key):
                continue
            seen.add(key)
            section, brand = row['subcategory'], row['brand']
            sub_rank[section] += 1
            brand_rank[brand] += 1
            ranked.append((max(brand_rank[brand] - 3, 0) + (max(sub_rank[section]-4, 0) if many_sections else 0), row))
        ranked.sort(key=lambda entry: (entry[0], -Decimal(entry[1]['local_stock'])))
        queue.extend(row for _, row in ranked[:limit])
    return queue


def main():
    data = json.loads((BASE / 'extended_market_candidates.json').read_text(encoding='utf-8'))
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 26
    work = candidates(data, limit)
    out = BASE / 'extended_market_matches.json'
    outcomes = json.loads(out.read_text(encoding='utf-8')) if out.exists() else {}
    browser_file = BASE / 'extended_over_browser.json'
    manually_seen = json.loads(browser_file.read_text(encoding='utf-8')) if browser_file.exists() else {}
    if '--browser-only' in sys.argv:
        work = [row for row in data if row['id'] in manually_seen and not (outcomes.get(row['id']) or {}).get('offers')]
    else:
        work = [row for row in work if outcomes.get(row['id']) is None]
    group_order = {'Мобильные устройства': 0, 'Ноутбуки': 1, 'Бытовая техника': 2, 'Сетевое оборудование': 3}
    work.sort(key=lambda row: group_order[row['group']])
    with httpx.Client(follow_redirects=True, timeout=7, limits=httpx.Limits(max_connections=18)) as client:
        try:
            result = get(client, 'https://arondite.kz/sitemap.xml')
            root = ET.fromstring(result.content)
            pairs = [(unquote(urlsplit(t.text).path).removesuffix('.html'), t.text) for t in root.iter() if t.tag.endswith('}loc') and t.text and '/product-' in t.text]
        except (httpx.TransportError, ET.ParseError):
            pairs = []

        def safe(fn):
            try:
                return fn()
            except (httpx.TransportError, httpx.InvalidURL):
                return None

        def check(row):
            if row['id'] in manually_seen:
                over = {'club': manually_seen[row['id']], 'title': row['name']}
            else:
                with httpx.Client(follow_redirects=True, timeout=12) as storefront:
                    over = safe(lambda: over_card(storefront, row))
                    if not over:
                        over = safe(lambda: over_from_search(storefront, row))
            if not over:
                return row['id'], None
            offers = [safe(lambda: green_price(client, row)), safe(lambda: search(client, row, 'force')),
                      safe(lambda: competitor(client, row)), safe(lambda: arondite(client, row, pairs))]
            if row['group'] != 'Сетевое оборудование' and sum(bool(x) for x in offers) < 2:
                offers.append(safe(lambda: sulpak(client, row)))
            offers = sorted((x for x in offers if x and x['price'] > 0), key=lambda x: (x['price'], x['seller']))
            return row['id'], {**row, **over, 'offers': offers}

        print(json.dumps(dict(Counter(row['group'] for row in work)), ensure_ascii=False), flush=True)
        with ThreadPoolExecutor(max_workers=7) as pool:
            futures = [pool.submit(check, row) for row in work]
            for i, future in enumerate(as_completed(futures), start=1):
                key, item = future.result()
                outcomes[key] = item
                if i % 15 == 0 or i == len(futures):
                    out.write_text(json.dumps(outcomes, ensure_ascii=False, indent=2), encoding='utf-8')
                    print(f'{i}/{len(work)}; with an offer: {sum(bool(x and x["offers"]) for x in outcomes.values())}', flush=True)
    selected = [row for row in outcomes.values() if row and row['offers'] and core_model(row)]
    print(json.dumps(dict(Counter(x['group'] for x in selected)), ensure_ascii=False))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
