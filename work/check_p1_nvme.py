import os
import json
import pathlib
import runpy
import sys
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings


ROOT = pathlib.Path(os.environ['TENDER_PROJECT'])
old_lookup = pathlib.Path(os.environ['P1_READER'])
legacy = runpy.run_path(str(old_lookup))
settings.configure(P1_API_TOKEN=legacy['token'])
sys.path.insert(0, str(ROOT / 'src'))
from tender_search.core.p1_catalog import procurement_offers


TARGETS = {
    10152: 'P300P512GM28', 17459: 'NT01N930E-512G-E4X',
    10684: 'AP512GAS2280P4-1', 29280: 'SNV3S/1000G',
    42996: 'LNM620X001T-RNNNG', 41741: 'TM8FFE001T0C129',
    40307: 'WDS100T5B0E', 9753: 'TM8FPD002T0C101',
    29281: 'SNV3S/2000G', 22382: 'MZ-V9P2T0BW',
}
WEB_IDS = dict(zip(TARGETS, (23457, 23267, 22917, 57547, 71703, 70422, 69014, 41222, 57548, 38364)))


def check_feed():
    try:
        with urllib.request.urlopen('https://over-shop.kz/sku.xml', timeout=20) as stream:
            root = ET.parse(stream).getroot()
        local = lambda tag: tag.rsplit('}', 1)[-1]
        first = next(iter(root), None)
        if first is None:
            return
        print(json.dumps({'feed': local(root.tag), 'row': local(first.tag), 'row_attributes': list(first.attrib), 'fields': [local(node.tag) for node in first]}, ensure_ascii=False), flush=True)
        expected_ids = {str(value) for value in WEB_IDS.values()}
        for item in root:
            fields = {local(node.tag): (node.text or '').strip() for node in item}
            url = fields.get('url', '')
            if url.rstrip('/').rsplit('/', 1)[-1] in expected_ids:
                print(json.dumps(fields, ensure_ascii=False), flush=True)
    except (OSError, ET.ParseError) as error:
        print(f'Category feed: {type(error).__name__}', flush=True)


def main():
    fetch = legacy['fetch']
    for size in (500, 250, 100):
        try:
            first = fetch(0, size)
            break
        except urllib.error.HTTPError as error:
            if error.code not in (400, 413, 422):
                raise
    else:
        raise ValueError('P1 page size rejected')
    pages, total = first['totalPages'], first['totalElements']
    print(f'P1 pages: {pages}, records: {total}', flush=True)
    found = {article.casefold(): [] for article in TARGETS.values()}
    scanned = 0
    with ThreadPoolExecutor(max_workers=5) as pool:
        feed = pool.submit(check_feed)
        for index, value in enumerate(pool.map(lambda n: first if n == 0 else fetch(n, size), range(pages))):
            if (value['currentPage'], value['totalPages'], value['totalElements']) != (index, pages, total):
                raise ValueError('P1 pagination changed')
            scanned += len(value['pageItems'])
            for item in value['pageItems']:
                article = str(item.get('article') or '').strip().casefold()
                if article in found:
                    found[article].append(item)
        feed.result()
    if scanned != total:
        raise ValueError('P1 catalog read was incomplete')
    for sku, article in TARGETS.items():
        matches = []
        for item in found[article.casefold()]:
            info = procurement_offers(item)
            offers = sorted(info['offers'], key=lambda offer: (offer['origin_city'] != 'Алматы', offer['purchase_unit_gross'], offer['warehouse']))
            matches.append({'p1Sku': item.get('skuOver'), 'name': item.get('name'), 'archived': item.get('isArchived'), 'category': item.get('category'), 'offers': offers, 'excluded': info['excluded_warehouses'], 'unknown': info['unknown_warehouses']})
        print(json.dumps({'webSku': sku, 'article': article, 'matches': matches}, ensure_ascii=False, default=str))


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if sys.argv[1:] == ['--feed']:
        check_feed()
    else:
        main()
