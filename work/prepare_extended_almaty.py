import json
import sys
from collections import Counter
from decimal import Decimal

from bulk_retail import BASE, normalize
from extended_market_lookup import core_model


GROUPS = ['Ноутбуки', 'Бытовая техника', 'Сетевое оборудование', 'Мобильные устройства']


def main():
    prior = json.loads((BASE / 'bulk_report_data.json').read_text(encoding='utf-8'))
    old_offers = json.loads((BASE / 'multi-market-audit.json').read_text(encoding='utf-8'))
    assert len(prior['rows']) == len(old_offers)
    matches = json.loads((BASE / 'extended_market_matches.json').read_text(encoding='utf-8'))
    reviewed_file = BASE / 'extended_named_shops.json'
    if reviewed_file.exists():
        reviewed = json.loads(reviewed_file.read_text(encoding='utf-8'))
        # Individually checked exact articles, live prices and order availability.
        additions = [('88925', 'air_ispace', 'iSpace', 648990), ('67472', 'iphone_next', 'NextIT', 744053),
                     ('89919', 'notebookpro', 'NotebookPro', 643800), ('80636', 'acer_sulpak', 'Sulpak', 378990)]
        for key, record, seller, price in additions:
            row, card = matches.get(key), reviewed[record]
            if row and card['status'] == 200 and any(str(price) in ''.join(str(line).split()) for line in card['lines'][:58]):
                if not any(v['seller'] == seller for v in row['offers']):
                    row['offers'].append(dict(price=price, seller=seller, source=card['url'], comp_title=card['name']))
    seen = set()
    selected = []
    ranked = sorted((p for p in matches.values() if p and p['offers'] and core_model(p)),
                    key=lambda p: (GROUPS.index(p['group']), -int(bool(p.get('hit'))), -Decimal(p['local_stock'])))
    for row in ranked:
        key = row['group'], normalize(row['article'])
        if key in seen:
            continue
        seen.add(key)
        selected.append(row)
    counts = Counter(p['group'] for p in selected)
    assert all(counts.get(group, 0) > 0 for group in GROUPS), counts
    offers = [{'id': row['id'], 'p1': float(row['purchase']['purchase_unit_gross']), 'club': row['club'], 'offers': row['offers']} for row in selected]
    source = {'rows': prior['rows'] + selected, 'audit': old_offers + offers}
    path = BASE / 'extended-almaty-data.json'
    path.write_text(json.dumps(source, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({'new': len(selected), 'total': len(source['rows']), 'new_offers': sum(len(p['offers']) for p in selected),
                      'new_multi': sum(len(p['offers']) > 1 for p in selected), 'categories': dict(counts)}, ensure_ascii=False))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
