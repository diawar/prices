import json
import pathlib
import sys
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

from check_p1_nvme import legacy, procurement_offers


def main(product_ids):
    with urllib.request.urlopen('https://over-shop.kz/sku.xml', timeout=30) as stream:
        feed = ET.parse(stream).getroot()
    selected = {}
    for item in feed:
        url = (item.findtext('url') or '').strip()
        web_id = url.rstrip('/').rsplit('/', 1)[-1]
        if web_id in product_ids:
            selected[(item.findtext('sku') or '').strip()] = {'id': web_id, 'url': url}

    fetch = legacy['fetch']
    first = fetch(0, 500)
    totals = first['totalPages'], first['totalElements']
    scanned = 0
    with ThreadPoolExecutor(max_workers=5) as pool:
        for index, page in enumerate(pool.map(lambda n: first if n == 0 else fetch(n, 500), range(totals[0]))):
            if (page['currentPage'], page['totalPages'], page['totalElements']) != (index, *totals):
                raise ValueError('P1 pagination changed')
            scanned += len(page['pageItems'])
            for product in page['pageItems']:
                sku = str(product.get('skuOver', '')).strip()
                if sku not in selected or product.get('isArchived'):
                    continue
                row = selected[sku]
                if 'article' in row:
                    raise ValueError(f'Duplicate P1 SKU {sku}')
                offers = procurement_offers(product)['offers']
                local = [offer for offer in offers if offer['origin_city'] == 'Алматы']
                row.update(sku=sku, article=product.get('article'), name=product.get('name'),
                           purchase=min(local, key=lambda offer: offer['purchase_unit_gross']) if local else None)
    if scanned != totals[1]:
        raise ValueError('P1 catalog read was incomplete')
    out = {row['id']: row for row in selected.values()}
    pathlib.Path(__file__).with_name('compare_p1_catalog.json').write_text(json.dumps(out, ensure_ascii=False, default=str, indent=2), encoding='utf-8')
    print(f'Feed: {len(selected)}/{len(product_ids)}; P1: {sum("article" in row for row in out.values())}; local prices: {sum(bool(row.get("purchase")) for row in out.values())}')


if __name__ == '__main__':
    main(set(sys.argv[1:]))
