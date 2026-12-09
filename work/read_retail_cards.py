import json
import pathlib
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import httpx
from bs4 import BeautifulSoup


CARDS = {
    'cpu5600': 'https://directshop.kz/products/protsessor-amd-ryzen-5-5600-35-ghz-oem-100-000000927',
    'cpu12400': 'https://directshop.kz/products/intel-core-i5-12400f-CM8071504555318',
    'GBds': 'https://www.directshop.kz/products/videokarta-gigabyte-geforce-rtx-5060-windforce-oc-8gb',
    'GBs': 'https://www.sulpak.kz/g/videokartiy-gigabyte-1152-181',
    'ASUSflex': 'https://flexcom.kz/p135529939-videokarta-asus-dual.html',
    'ASUSit': 'https://shop-it.kz/p127656761-videokarta-asus-nvidia.html',
    'ASUSdirect': 'https://directshop.kz/all-products?keyword=DUAL-RTX5060-O8G',
    'RAMgr': 'https://greenprice.kz/operativnaja-pamjat-kingston-fury-beast-kf560c36bbe2k2-32-32-gb-chernyj/',
    'RAMds': 'https://directshop.kz/products/kingston-ddr5-6000-kf560c36bbe2k2-32',
    'RAMflex': 'https://flexcom.kz/p132064949-komplekt-modulej-pamyati.html',
    'ASRock': 'https://directshop.kz/products/asrock-a520m-hvs',
    'GigBoard': 'https://directshop.kz/products/gigabyte-a520m-s2h',
    'MSIboard': 'https://directshop.kz/all-products?keyword=MSI%20A520M%20PRO',
    'K120s': 'https://www.sulpak.kz/g/provodnaya_klaviatura_logitech_k120_920_002522',
    'K120a': 'https://www.apltech.kz/tovar/48236/logitech-k120-920-002522',
    'K120n': 'https://nextit.kz/almaty/product/klaviatura-logitech-k120-for-business-920-002522',
    'G102star': 'https://starlinecomp.kz/magazin/product/igrovaya-mysh-logitech-g102-lightsync-black-910-005823/',
    'M185cy': 'https://cybershop.kz/catalog/product/910-002239/',
    'M185gr': 'https://greenprice.kz/mysh-besprovodnaja-logitech-m185-910-002239-cherno-sinij/',
    'DKar': 'https://arondite.kz/product-delux-dlk-290ub.html',
    'DKdesk': 'https://deskpro.kz/product/klaviatura-delux-dlk-290ub',
    'DKbe': 'https://bepoint.kz/product/30839',
    'DKforce': 'https://forcecom.kz/catalog/keyboards/model/176235/',
    'HPblack': 'https://www.technodom.kz/p/igrovaya-garnitura-hyperx-cloud-iii-black-727a8aa-273029',
    'HPblackx': 'https://x7.kz/product/garnitura_hyperx_cloud_iii_gaming_headset_black_727a8aa_727a8aa_hyperx_52669/',
    'HPred': 'https://www.sulpak.kz/g/naushniki_hyperx_cloud_iii_gaming_headset_727a9aa_red',
    'HPred2': 'https://345.kz/p131819520-garnitura-hyperx-cloud.html',
    'AOCcx': 'https://cybershop.kz/catalog/product/24B3HA2~01/',
    'AOCrt': 'https://rtsit.kz/catalog/monitors/monitor-23-8-aoc-24b3ha2-01-black/',
    'Lenovo': 'https://directshop.kz/all-products?keyword=64B5KAT1EU',
}


def read(key_url):
    key, url = key_url
    try:
        response = httpx.get(url, follow_redirects=True, timeout=12)
        doc = BeautifulSoup(response.text, 'html.parser')
        heading = doc.find('h1')
        structured = []
        for tag in doc.find_all('script', type='application/ld+json'):
            if tag.string and ('"Product"' in tag.string or '"Offer"' in tag.string):
                structured.append(tag.string[:3800])
        text = doc.get_text('\n', strip=True)
        shipping = re.compile(r'наличи|складе|самовывоз|доставк[аи].{0,25}Алматы|Алматы.{0,30}магазин|от \d+\s*шт|под заказ|раскладк', re.I)
        amount = re.compile(r'^[\d\s,.]+\s*(?:₸|тг\.?|тнг)(?:\s*/шт)?$|Клубная цена|при оплате картой|цена от|выберите город', re.I)
        lines = text.splitlines()
        index = lines.index(heading.get_text(' ', strip=True)) if heading and heading.get_text(' ', strip=True) in lines else 0
        important = [(i + index, line) for i, line in enumerate(lines[index:index + 550]) if amount.search(line) or shipping.search(line)]
        links = [(a.get_text(' ', strip=True), str(response.url.join(a['href']))) for a in doc.select('a[href*="products/"]') if a.get_text(' ', strip=True)]
        meta = [(t.get('property') or t.get('itemprop') or t.get('name'), t.get('content')) for t in doc.find_all('meta') if re.search('price|availability|sku', str(t.get('property') or t.get('itemprop') or t.get('name') or ''), re.I)]
        return key, {'status': response.status_code, 'url': str(response.url), 'name': heading.get_text(' ', strip=True) if heading else '', 'lines': lines[index:index + 350], 'hits': important[:40], 'links': list(dict.fromkeys(links))[:30], 'structured': structured, 'meta': meta}
    except Exception as error:
        return key, {'url': url, 'error': str(error)}


def main():
    base = pathlib.Path(__file__).parent
    feed = json.loads((base / 'compare_p1_catalog.json').read_text(encoding='utf-8'))
    source = {**{'OVER' + key: row['url'] for key, row in feed.items()}, **CARDS}
    additional = base / 'extra_retail_urls.json'
    if additional.exists():
        source.update(json.loads(additional.read_text(encoding='utf-8')))
    keys = set(sys.argv[1:])
    if keys:
        source = {key: url for key, url in source.items() if key in keys}
    with ThreadPoolExecutor(max_workers=9) as executor:
        data = dict(executor.map(read, source.items()))
    out = base / 'retail_cards.json'
    existing = json.loads(out.read_text(encoding='utf-8')) if out.exists() else {}
    existing.update(data)
    out.write_text(json.dumps(existing, ensure_ascii=False), encoding='utf-8')
    print(f'Read {len(data)} cards, HTTP 200: {sum(row.get("status") == 200 for row in data.values())}')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
