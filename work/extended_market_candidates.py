import json
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter

from bulk_market import BASE, build_candidates


def group_for(route):
    root, sections = route[1], route[2:-1]
    if root == 'noutbuki_i_kompyutery' and sections and sections[0] == 'noutbuki':
        return 'Ноутбуки'
    if root.startswith('bytovaya_tekhnika') or root.startswith('bytovaya_tehnika'):
        return 'Бытовая техника'
    if root.startswith(('setevoe_oborudovanie', 'setevoye_oborudovanie')):
        return 'Сетевое оборудование'
    if root.startswith('mobilnye_ustroystva'):
        return 'Мобильные устройства'


def main():
    with urllib.request.urlopen('https://over-shop.kz/sku.xml', timeout=35) as response:
        root = ET.parse(response).getroot()
    paths = Counter()
    index = {}
    for item in root:
        sku, url = (item.findtext(key, '').strip() for key in ('sku', 'url'))
        route = urllib.parse.urlsplit(url).path.strip('/').split('/')
        if len(route) < 4 or not route[-1].isdigit() or not sku:
            continue
        paths[route[1]] += 1
        if group := group_for(route):
            index[sku] = dict(id=route[-1], sku=sku, url=url, group=group, subcategory=route[2])
    print(json.dumps(dict(paths), ensure_ascii=False), flush=True)
    print(json.dumps(dict(Counter(x['group'] for x in index.values())), ensure_ascii=False), flush=True)
    result = build_candidates(index)
    (BASE / 'extended_market_candidates.json').write_text(json.dumps(result, ensure_ascii=False, default=str), encoding='utf-8')
    print(json.dumps(dict(Counter(x['group'] for x in result)), ensure_ascii=False), flush=True)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
