import json
import math
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from verify_bulk_xlsx import BASE, OFFICE, RELS, SHEET, add_links, tag


OUT = BASE.parent / 'outputs' / 'OVER — предложения под каждым товаром.xlsx'
LINKS = 'stacked-market-links.json'
EXTENDED = '--extended' in sys.argv


def check():
    expected_links = json.loads((BASE / LINKS).read_text(encoding='utf-8'))
    data = json.loads((BASE / 'stacked-market-audit.json').read_text(encoding='utf-8'))
    master = json.loads((BASE / ('extended-almaty-data.json' if EXTENDED else 'multi-market-audit.json')).read_text(encoding='utf-8'))
    original = {row['id']: row for row in (master['audit'] if EXTENDED else master)}
    counts = []
    with ZipFile(OUT) as z:
        assert z.testzip() is None
        sheet = ET.fromstring(z.read(SHEET))
        relations = {r.get('Id'): r.get('Target') for r in ET.fromstring(z.read(RELS))}
        links = {el.get('ref'): relations[el.get(f'{{{OFFICE}}}id')] for el in sheet.find(tag('hyperlinks'))}
        assert links == expected_links
        cells = {c.get('r'): c for c in sheet.iter(tag('c'))}
        assert not any(el.get('t') == 'e' for el in cells.values())
        assert sheet.find('.//' + tag('pane')).get('ySplit') == '8'
        workbook = ET.fromstring(z.read('xl/workbook.xml'))
        assert [e.get('name') for e in workbook.find(tag('sheets'))] == ['Алматы']
        styles = ET.fromstring(z.read('xl/styles.xml')).find(tag('dxfs'))
        rules = {rule.get('operator'): rule for node in sheet.findall(tag('conditionalFormatting'))
                 if node.get('sqref', '').startswith('H9:I') for rule in node}
        for operator, color in (('lessThan', '93F05A'), ('greaterThan', 'FF8A8A')):
            rule = rules[operator]
            assert rule.findtext(tag('formula')) == '0'
            fill = styles[int(rule.get('dxfId'))].find(tag('fill'))
            assert fill is not None and any(n.get('rgb', '').upper().endswith(color) for n in fill.iter()), operator

        def numeric(ref, expected, formula=False):
            el = cells[ref]
            assert math.isclose(float(el.findtext(tag('v'))), expected, abs_tol=1e-8), (ref, expected)
            if formula:
                assert el.find(tag('f')) is not None, ref

        for item in data:
            i = item['line']
            assert f'B{i}' in links
            numeric(f'C{i}', item['p1'])
            numeric(f'E{i}', item['club'])
            numeric(f'D{i}', (item['club']-item['p1'])/item['p1'], True)
            expected = sorted((offer['price'], offer['seller'], offer['source']) for offer in original[item['id']]['offers'] if offer)
            saved = sorted((offer['price'], offer['seller'], offer['source']) for offer in item['offers'])
            assert saved == expected
            counts.append(len(saved))
            for offset, offer in enumerate(item['offers'], 1):
                r = offer['row']
                price = offer['price']
                assert r == i + offset
                assert links[f'F{r}'] == offer['source']
                numeric(f'F{r}', price)
                numeric(f'G{r}', (price - item['p1']) / item['p1'], True)
                numeric(f'H{r}', item['club'] - price, True)
                numeric(f'I{r}', (item['club'] - price) / price, True)
    assert len(data) == len(original)
    print(f'Validated {len(data)} products, {sum(counts)} offers, {sum(n > 1 for n in counts)} products with multiple offers and {len(links)} links')


if __name__ == '__main__':
    if '--check' not in sys.argv:
        add_links(LINKS, 'stacked-market-raw.xlsx', OUT)
    check()
