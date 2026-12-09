import json
import math
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from zipfile import ZipFile

from verify_bulk_xlsx import BASE, OFFICE, RELS, SHEET, add_links, tag


OUT = BASE.parent / 'outputs' / 'OVER — сравнение с несколькими продавцами.xlsx'
LINKS = 'multi-market-links.json'


def verify():
    audits = json.loads((BASE / 'multi-market-audit.json').read_text(encoding='utf-8'))
    expected_links = json.loads((BASE / LINKS).read_text(encoding='utf-8'))
    stats = Counter()
    groups = Counter()
    with ZipFile(OUT) as z:
        assert z.testzip() is None
        sheet = ET.fromstring(z.read(SHEET))
        relations = {r.get('Id'): r.get('Target') for r in ET.fromstring(z.read(RELS))}
        links = {el.get('ref'): relations[el.get(f'{{{OFFICE}}}id')] for el in sheet.find(tag('hyperlinks'))}
        assert links == expected_links
        cells = {c.get('r'): c for c in sheet.iter(tag('c'))}
        assert not any(el.get('t') == 'e' for el in cells.values())
        pane = sheet.find('.//' + tag('pane'))
        assert pane.get('ySplit') == '8' and pane.get('xSplit') == '2'

        def numeric(ref, expected, is_formula=False):
            el = cells[ref]
            assert math.isclose(float(el.findtext(tag('v'))), expected, abs_tol=1e-8), (ref, expected)
            if is_formula:
                assert el.find(tag('f')) is not None, ref

        for row in audits:
            n, club, purchase = row['rowNumber'], row['club'], row['p1']
            available = [offer for offer in row['offers'] if offer]
            count = len(available)
            stats['total'] += 1
            stats['offers'] += count
            stats['multi'] += count >= 2
            stats['three_plus'] += count >= 3
            if not row['inactive'] and count >= 2:
                stats['multi_active'] += 1
                best = min(offer['price'] for offer in available)
                stats['over_higher'] += club > best
                stats['over_lower'] += club < best
                stats['equal'] += club == best
            numeric(f'L{n}', count, True)
            if available:
                best = min(offer['price'] for offer in available)
                numeric(f'M{n}', best, True)
                numeric(f'O{n}', club - best, True)
                numeric(f'P{n}', (club - best) / best, True)
            for offer, cols in zip(row['offers'], [('Q','R','S','T'), ('U','V','W','X'), ('Y','Z','AA','AB'), ('AC','AD','AE','AF'), ('AG','AH','AI','AJ')]):
                if not offer:
                    assert f'{cols[0]}{n}' not in links
                    continue
                a, b, c, d = (f'{col}{n}' for col in cols)
                price = offer['price']
                assert links[a] == offer['source']
                groups[offer['seller'].split(' (')[0]] += 1
                numeric(a, price)
                numeric(b, (price - purchase) / purchase, True)
                numeric(c, club - price, True)
                numeric(d, (club - price) / price, True)
        numeric('M7', stats['multi'], True)
    print(json.dumps({'coverage': dict(stats), 'sellers': dict(groups), 'links': len(links)}, ensure_ascii=False))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if '--check' not in sys.argv:
        add_links(LINKS, 'multi-market-raw.xlsx', OUT, freeze_columns=True)
    verify()
