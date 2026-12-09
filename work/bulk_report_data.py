import json
from collections import Counter
from pathlib import Path


BASE = Path(__file__).parent
PRIOR = [
    ('23286', 'Процессоры', 58800, 'Directshop', 'cpu5600'),
    ('23536', 'Процессоры', 58800, 'Directshop', 'cpu12400'),
    ('64510', 'Видеокарты', 300489, 'ITMag', 'GBitmag'),
    ('64686', 'Видеокарты', 320166, 'Shop-IT', 'ASUSit'),
    ('61183', 'Оперативная память', 365880, 'Directshop', 'RAMds'),
    ('28145', 'Материнские платы', 28015, 'Directshop', 'ASRock'),
    ('38412', 'Материнские платы', 28200, 'Directshop', 'GigBoard'),
    ('65902', 'Блоки питания', 14427, 'Vendara', 'PSU550v'),
    ('65901', 'Блоки питания', 18980, 'Bepoint', 'PSU600be'),
    ('23457', 'NVMe SSD', 39970, 'Directshop', 'https://directshop.kz/products/patriot-p300-p300p512gm28'),
    ('23267', 'NVMe SSD', 40135, 'Flexcom', 'https://flexcom.kz/p135855076-tverdotelnyj-nakopitel-ssd.html'),
    ('22917', 'NVMe SSD', 51850, 'Victory', 'https://victory.kz/product/ssd-apacer-ap512gas2280p4-1'),
    ('57547', 'NVMe SSD', 74440, 'Directshop', 'https://directshop.kz/products/kingston-snv3s-1000g'),
    ('71703', 'NVMe SSD', 92330, 'Arondite', 'https://arondite.kz/product-lexar-lnm620x001t-rnnng.html'),
    ('70422', 'NVMe SSD', 93560, 'GreenPrice', 'https://greenprice.kz/1-tb-ssd-disk-teamgroup-g50-tm8ffe001t0c129-chernyj/'),
    ('69014', 'NVMe SSD', 91453, 'Ants', 'https://ants.kz/catalog/ssd-nakopiteli/tovar-101217/'),
    ('41222', 'NVMe SSD', 144880, 'Directshop', 'MP33ds'),
    ('57548', 'NVMe SSD', 148390, 'Directshop', 'https://directshop.kz/products/kingston-nv3-snv3s-2000g'),
    ('38364', 'NVMe SSD', 241625, 'Sauda24 (картой)', 'https://sauda24.kz/products/ssd-samsung-990-pro-2-tb-m.2-2280-pcie-4.0-x4-mz-v9p2t0bw'),
    ('54000', 'Мониторы', 37641, 'RT Solution', 'AOCrt'),
    ('67804', 'Мониторы', 42500, 'Directshop', 'Lenovo'),
    ('25827', 'Мыши', 12990, 'StarlineComp', 'G102star'),
    ('28703', 'Мыши', 7970, 'GreenPrice', 'M185gr'),
    ('28452', 'Клавиатуры', 4290, 'NextIT', 'K120n'),
    ('39554', 'Гарнитуры и наушники', 64990, 'Technodom', 'HPblack'),
    ('39555', 'Гарнитуры и наушники', 52290, 'Sulpak', 'HPred'),
]
GROUP_ORDER = ['Процессоры', 'Видеокарты', 'Оперативная память', 'Материнские платы', 'Блоки питания',
               'Корпуса', 'Охлаждение', 'NVMe SSD', 'Внешние накопители', 'Мониторы', 'Мыши', 'Клавиатуры',
               'Комплекты клавиатура + мышь', 'Гарнитуры и наушники', 'Веб-камеры', 'Акустика']


def read(filename):
    return json.loads((BASE / filename).read_text(encoding='utf-8'))


def main():
    cards = read('retail_cards.json')
    old_p1 = read('compare_p1_catalog.json')
    fresh_p1 = {str(r['id']): r for r in read('bulk_candidates.json')}
    rows = []
    for key, group, price, seller, source in PRIOR:
        card = cards['OVER' + key]
        lines = card['lines']
        i = lines.index('Клубная цена')
        p1 = fresh_p1.get(key, old_p1[key])
        sold_out = 'Нет в наличии' in lines[i:i+9]
        note = 'Витрина OVER: нет в наличии' if sold_out else ''
        if key == '71703':
            note = 'Срок поставки подтверждает Arondite'
        rows.append({**p1, 'id': key, 'group': group, 'club': int(''.join(lines[i+1].split())), 'title': card['name'],
                     'price': price, 'seller': seller, 'source': source if source.startswith('https://') else cards[source]['url'],
                     'sold_out': sold_out, 'note': note, 'new': False})
    for row in read('bulk_matches_verified.json'):
        if any(prior['source'].rstrip('/') == row['source'].rstrip('/') for prior in rows):
            continue
        rows.append({**row, 'new': True})
    rows.sort(key=lambda row: (GROUP_ORDER.index(row['group']), -int(bool(row.get('hit'))), -float(row.get('local_stock') or 0), row['title']))
    totals = dict(total=len(rows), new=sum(row['new'] for row in rows), categories=dict(Counter(row['group'] for row in rows)),
                  high=sum(row['club'] > row['price'] and not row.get('sold_out') for row in rows),
                  low=sum(row['club'] < row['price'] and not row.get('sold_out') for row in rows),
                  equal=sum(row['club'] == row['price'] and not row.get('sold_out') for row in rows))
    (BASE / 'bulk_report_data.json').write_text(json.dumps({'rows': rows, 'totals': totals}, ensure_ascii=False), encoding='utf-8')
    print(totals)


if __name__ == '__main__':
    main()
