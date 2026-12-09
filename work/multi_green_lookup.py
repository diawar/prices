import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlencode

import httpx
from bs4 import BeautifulSoup

from bulk_retail import BASE, clean, get, has_article, normalize


def lookup(client, row):
    article = row['article']
    link = 'https://greenprice.kz/index.php?' + urlencode({'route': 'product/search', 'search': article})
    try:
        response = get(client, link)
        if response.status_code != 200:
            return None
        listing = BeautifulSoup(response.content, 'lxml')
        urls = dict.fromkeys(a['href'] for a in listing.find_all('a', href=True)
                             if a['href'].startswith('https://greenprice.kz/') and 'route=' not in a['href'] and has_article(a.get_text(' ', strip=True), article))
        matches = []
        for url in list(urls)[:4]:
            card = get(client, url)
            if card.status_code != 200:
                continue
            page = BeautifulSoup(card.content, 'lxml')
            if not page.h1:
                continue
            heading = page.h1.get_text(' ', strip=True)
            lines = [clean(v) for v in page.stripped_strings]
            start = next((i for i, v in enumerate(lines) if v == clean(heading)), None)
            if start is None:
                continue
            body = lines[start:start + 260]
            expected = normalize(row.get('brand'))
            if expected and expected not in normalize(heading):
                continue
            if not has_article(heading, article):
                continue
            at = next((j for j, v in enumerate(body) if v == 'В наличии'), None)
            nearby = ' '.join(body)
            coverage = bool(re.search(r'самовывоз\s*\(алматы\)|доставка курьером\s*:?\s*алматы', normalize(nearby)))
            local_shop = 'Доставка и оплата' in body and any('г. алматы,' in normalize(v) for v in lines)
            if at is None or 'в корзину' not in normalize(nearby) or not (coverage or local_shop):
                continue
            amounts = [v for v in body[max(0, at-8):at+1] if re.fullmatch(r'[\d ]+ ₸', v)]
            if not amounts:
                continue
            retail = int(amounts[-1].split('₸')[0].replace(' ', ''))
            matches.append(dict(price=retail, seller='GreenPrice', source=str(card.url), comp_title=heading))
        if matches:
            return min(matches, key=lambda offer: offer['price'])
    except (httpx.TransportError, httpx.InvalidURL):
        return None


def main():
    rows = json.loads((BASE / 'bulk_report_data.json').read_text(encoding='utf-8'))['rows']
    out = BASE / 'multi_green_matches.json'
    matches = json.loads(out.read_text(encoding='utf-8')) if out.exists() else {}
    for row in rows:
        if row['seller'] == 'GreenPrice':
            matches[row['id']] = {k: row[k] for k in ('price', 'seller', 'source')}
    jobs = [row for row in rows if row['id'] not in matches]
    with httpx.Client(follow_redirects=True, timeout=8, limits=httpx.Limits(max_connections=13)) as client:
        with ThreadPoolExecutor(max_workers=11) as pool:
            futures = {pool.submit(lookup, client, row): row['id'] for row in jobs}
            for i, future in enumerate(as_completed(futures), start=1):
                if offer := future.result():
                    matches[futures[future]] = offer
                if i % 35 == 0 or i == len(futures):
                    out.write_text(json.dumps(matches, ensure_ascii=False), encoding='utf-8')
                    print(f'GreenPrice {i}/{len(jobs)}, available offers: {len(matches)}', flush=True)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
