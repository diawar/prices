from pathlib import Path
from lxml import etree as E
from zipfile import ZipFile,ZIP_DEFLATED
from openpyxl import load_workbook
import json,math,sys
w=Path(__file__).resolve().parent
src=w/'common_city_base.xlsx';out=w.parent/'outputs'/'OVER — общие товары Алматы, Астаны и Павлодара.xlsx'
updated='--updated' in sys.argv
if updated:out=w.parent/'outputs'/'OVER — общие товары трёх городов — проверка 101 SKU.xlsx'
data={r['sku']:r for r in json.loads((w/('common_city_updated.json' if updated else 'common_city_data.json')).read_text(encoding='utf8'))}
links=json.loads((w/'common_city_links.json').read_text(encoding='utf8'))
rel='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
pkg='http://schemas.openxmlformats.org/package/2006/relationships'
def tag(x):return '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'+x
with ZipFile(src) as z:parts={k:z.read(k) for k in z.namelist()}
for i,ls in enumerate(links,1):
    k=f'xl/worksheets/sheet{i}.xml';rr=f'xl/worksheets/_rels/sheet{i}.xml.rels'
    d=E.fromstring(parts[k]);rs=E.fromstring(parts[rr]) if rr in parts else E.Element('{'+pkg+'}Relationships',nsmap={None:pkg})
    h=E.Element(tag('hyperlinks'))
    following={'printOptions','pageMargins','pageSetup','headerFooter','drawing','legacyDrawing','tableParts','extLst'}
    d.insert(next((n for n,node in enumerate(d) if E.QName(node).localname in following),len(d)),h)
    for n,(ref,url) in enumerate(ls.items(),1):
        key='src'+str(n);a=E.SubElement(h,tag('hyperlink'),ref=ref);a.set('{'+rel+'}id',key)
        E.SubElement(rs,'{'+pkg+'}Relationship',Id=key,Type=rel+'/hyperlink',Target=url,TargetMode='External')
    last=max(int(x.get('r')) for x in d.iter(tag('row')))
    fil=E.Element(tag('autoFilter'),ref='B8:'+{1:'S',2:'H',3:'L'}[i]+str(last))
    d.insert(d.index(d.find(tag('sheetData')))+1,fil)
    view=d.find('.//'+tag('sheetView'));pane=view.find(tag('pane'))
    if pane is None:pane=E.Element(tag('pane'));view.insert(0,pane)
    pane.attrib.update(dict(xSplit='2',ySplit='8',topLeftCell='C9',state='frozen',activePane='bottomRight'))
    for node in view.findall(tag('selection')):view.remove(node)
    E.SubElement(view,tag('selection'),pane='bottomRight',activeCell='C9',sqref='C9')
    for block in d.iter(tag('conditionalFormatting')):
        first=block.get('sqref').split(':')[0]
        for rule in block:
            op=rule.attrib.pop('operator');rule.set('type','expression')
            rule.find(tag('formula')).text='AND(ISNUMBER('+first+'),'+first+('<' if op=='lessThan' else '>')+'0)'
    parts[k]=E.tostring(d,encoding='UTF-8',xml_declaration=True);parts[rr]=E.tostring(rs,encoding='UTF-8',xml_declaration=True)
with ZipFile(out,'w',ZIP_DEFLATED) as z:
    for k,b in parts.items():z.writestr(k,b)
b=load_workbook(out,data_only=True);sh=b.worksheets[0];seen=set();triple=[]
for n in range(9,sh.max_row+1):
    s=str(sh.cell(n,3).value);v=data[s];assert s not in seen;seen.add(s)
    assert sh.cell(n,2).hyperlink.target==v['url']
    compares=loss=0
    for i,c in enumerate(v['city']):
        j=6+4*i;assert sh.cell(n,j).value==(c['club'] or 'н/д')
        if c['comp']:assert sh.cell(n,j+1).value==c['comp'] and sh.cell(n,j+1).hyperlink.target==c['url']
        if c['club'] and c['comp']:
            diff=c['club']-c['comp'];compares+=1;loss+=diff>0
            assert sh.cell(n,j+2).value==diff and math.isclose(sh.cell(n,j+3).value,diff/c['comp'],abs_tol=1e-10)
        else:assert sh.cell(n,j+2).value in ('',None)
    assert sh.cell(n,18).value==compares and sh.cell(n,19).value==loss,(n,sh.cell(n,19).value,loss)
    if loss==3:triple.append(s)
assert seen==set(data) and len(links[1])==sum(any(c['reason'] for c in v['city']) for v in data.values())
if updated:
    a=b['Проверка 101 SKU'];audit={r['sku'] for r in data.values() if r['audit']}
    assert len(audit)==101 and {str(a.cell(n,3).value) for n in range(9,a.max_row+1)}==audit and a.max_row==109
    for n in range(9,a.max_row+1):
        r=data[str(a.cell(n,3).value)]
        assert a.cell(n,11).value==sum(bool(c['club'] and c['comp']) for c in r['city'])
        for j,c in enumerate(r['city']):
            for off,k,before in [(0,'club','oldClub'),(1,'comp','oldComp')]:
                cell=a.cell(n,5+j*2+off)
                assert cell.hyperlink and (('Добавлена' in cell.value)==(not c[before] and bool(c[k])))
    assert all(not c['reason'] or c['club']>c['comp'] for r in data.values() for c in r['city'])
    confirmed=0
    for ix,city in enumerate(['Алматы','Астана','Павлодар']):
        vals=[r['city'][ix] for r in data.values()]
        assert sum(not c['oldClub'] for c in vals)==[97,95,99][ix]
        assert sum(not c['oldComp'] for c in vals)==[0,0,25][ix]
        confirmed+=sum(bool(c['club'] and c['comp']) for c in vals)
    assert confirmed==sum(sh.cell(n,18).value for n in range(9,sh.max_row+1))
    assert all(url.startswith(('https://','http://')) for sheet in links for url in sheet.values())
print('Verified',len(seen),len(links[1]),triple)
