import json
import math
import pathlib
import sys
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile


BASE = pathlib.Path(__file__).parent
OUT = BASE.parent / 'outputs' / 'OVER — сравнение цен Алматы.xlsx'
SHEET = 'xl/worksheets/sheet1.xml'
RELS = 'xl/worksheets/_rels/sheet1.xml.rels'
MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
OFFICE = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PACKAGE = 'http://schemas.openxmlformats.org/package/2006/relationships'
ET.register_namespace('', MAIN)
ET.register_namespace('r', OFFICE)


def tag(name):
    return f'{{{MAIN}}}{name}'


def add_links(links_file='bulk-links.json', raw_file='bulk-raw.xlsx', output=OUT, freeze_columns=False):
    links = json.loads((BASE / links_file).read_text(encoding='utf-8'))
    with ZipFile(BASE / raw_file) as old:
        sheet = ET.fromstring(old.read(SHEET))
        relations = ET.fromstring(old.read(RELS)) if RELS in old.namelist() else ET.Element('Relationships', xmlns=PACKAGE)
        if (existing := sheet.find(tag('hyperlinks'))) is not None:
            sheet.remove(existing)
        for relation in list(relations):
            if relation.get('Type') == OFFICE + '/hyperlink':
                relations.remove(relation)
        if freeze_columns:
            view = sheet.find('.//' + tag('sheetView'))
            pane = view.find(tag('pane'))
            pane.attrib.update(xSplit='2', ySplit='8', topLeftCell='C9', activePane='bottomRight', state='frozen')
            for selection in list(view.findall(tag('selection'))):
                view.remove(selection)
            ET.SubElement(view, tag('selection'), pane='bottomRight', activeCell='C9', sqref='C9')
        used = {r.get('Id') for r in relations}
        group = ET.Element(tag('hyperlinks'))
        for index, (ref, target) in enumerate(links.items(), start=1000):
            rid = f'rId{index}'
            if rid in used or not target.startswith('https://'):
                raise ValueError('Invalid hyperlink relationship')
            ET.SubElement(group, tag('hyperlink'), {'ref': ref, f'{{{OFFICE}}}id': rid})
            ET.SubElement(relations, 'Relationship', Id=rid, Type=OFFICE + '/hyperlink', Target=target, TargetMode='External')
        for i, child in enumerate(sheet):
            if child.tag.rsplit('}', 1)[-1] in {'printOptions', 'pageMargins', 'pageSetup', 'headerFooter', 'rowBreaks', 'colBreaks', 'customProperties', 'cellWatches', 'ignoredErrors', 'smartTags', 'drawing', 'legacyDrawing', 'legacyDrawingHF', 'picture', 'oleObjects', 'controls', 'webPublishItems', 'tableParts', 'extLst'}:
                sheet.insert(i, group)
                break
        else:
            sheet.append(group)
        with ZipFile(output, 'w', ZIP_DEFLATED) as result:
            for entry in old.infolist():
                if entry.filename not in (SHEET, RELS):
                    result.writestr(entry, old.read(entry))
            result.writestr(SHEET, ET.tostring(sheet, encoding='utf-8', xml_declaration=True))
            result.writestr(RELS, ET.tostring(relations, encoding='utf-8', xml_declaration=True))


def verify():
    data = json.loads((BASE / 'bulk_report_data.json').read_text(encoding='utf-8'))
    links = json.loads((BASE / 'bulk-links.json').read_text(encoding='utf-8'))
    with ZipFile(OUT) as z:
        assert z.testzip() is None
        sheet = ET.fromstring(z.read(SHEET))
        relationships = ET.fromstring(z.read(RELS))
        entries = {x.get('Id'): x.get('Target') for x in relationships}
        found_links = {x.get('ref'): entries[x.get(f'{{{OFFICE}}}id')] for x in sheet.find(tag('hyperlinks'))}
        assert found_links == links
        cells = {cell.get('r'): cell for cell in sheet.iter(tag('c'))}
        assert not any(cell.get('t') == 'e' for cell in cells.values())
        assert sheet.find('.//' + tag('pane')).get('ySplit') == '8'

        def numeric(ref):
            return float(cells[ref].findtext(tag('v')))

        for addr, metric in (('D7', 'total'), ('F7', 'high'), ('H7', 'low')):
            assert numeric(addr) == data['totals'][metric]
        n = 8
        group = ''
        for record in data['rows']:
            if group != record['group']:
                n += 1
                group = record['group']
            n += 1
            cost, club, comp = float(record['purchase']['purchase_unit_gross']), record['club'], record['price']
            assert found_links[f'B{n}'] == record['url']
            assert found_links[f'F{n}'] == record['source']
            for col, expected in {'C': cost, 'D': (club-cost)/cost, 'E': club, 'F': comp, 'G': (comp-cost)/cost, 'H': club-comp, 'I': (club-comp)/comp}.items():
                assert math.isclose(numeric(f'{col}{n}'), expected, abs_tol=1e-9), (col, n, expected, numeric(f'{col}{n}'))
                if col in 'DGHI':
                    assert cells[f'{col}{n}'].find(tag('f')) is not None
    print(f'Validated {len(data["rows"])} rows, {len(found_links)} direct hyperlinks, source amounts, formulas and frozen header')


if __name__ == '__main__':
    if '--check' not in sys.argv:
        add_links()
    verify()
