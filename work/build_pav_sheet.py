import json,re,os
from pathlib import Path
from collections import defaultdict,Counter
from copy import deepcopy
from zipfile import ZipFile,ZIP_DEFLATED
from lxml import etree as E

w=Path(__file__).resolve().parent
out=w.parent/'outputs'/'OVER — предложения под каждым товаром.xlsx'
backup=w/'almaty-before-pavlodar.xlsx'
if not backup.exists():backup.write_bytes(out.read_bytes())
read=lambda file:json.loads((w/file).read_text(encoding='utf-8'))
m=read('extended-almaty-data.json'); products=m['rows']
offers=defaultdict(dict)
for file in ('pav-verified.json','pav-extra-sul.json','pav-white-confirmed.json','pav-manual.json',
             'pav2-ravelin.json','pav2-alser.json','pav2-sulpak.json'):
    if not (w/file).exists():continue
    for o in read(file):
        i=o['i']
        if o['seller']=='ALSER' and i==275:continue  # Archer T3U Plus differs from Archer T3U.
        if o['seller']=='Technodom' and (i in (90,96,151) or i==131 and ' RED ' in o['title']):continue
        if o['seller']=='Белый Ветер' and i in (71,218,219,220):continue  # Wi-Fi, V2 or a different colour
        old=offers[i].get(o['seller'])
        if not old or ('под заказ' in old['condition'],old['price'])>('под заказ' in o['condition'],o['price']):
            offers[i][o['seller']]=o
local_data=read('pav3-kascandidates.json')+read('pav3-kasextra.json')
direct={(o['i'],o['mid']):o for o in read('pav3-direct.json')}
local_additions=[]
for o in local_data:
    i=o['i']
    if i in (151,275):continue  # Conflicting M90 colours and Archer T3U Plus.
    seller={'18430177':'Technodom','Sulpak':'Sulpak','BELVETER':'Белый Ветер'}.get(o['mid'],o['seller'])
    if seller in offers.get(i,{}):continue
    verified=direct.get((i,o['mid']),o)
    note=verified['condition']
    if 'Kaspi' in note:note='В наличии · Павлодар · самовывоз 8 декабря (Kaspi)'
    offers[i][seller]=dict(verified,seller=seller,condition=note)
    local_additions.append((i,seller))
print('New local rows:',len(local_additions),len({i for i,_ in local_additions}),Counter(s for _,s in local_additions))
remaining={int(i) for i in read('pav4-missing.json')}
assert remaining==set(range(len(products)))-set(offers)
for o in read('pav4-final.json'):
    i=o['i']
    assert i in remaining and o['seller'] not in offers[i] and o['price']>0
    offers[i][o['seller']]=o
with ZipFile(backup) as z:parts={n:z.read(n) for n in z.namelist()}
def xml(k):return E.fromstring(parts[k])
ns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
rel='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
pr='http://schemas.openxmlformats.org/package/2006/relationships'
def tag(t):return '{%s}%s'%(ns,t)
def write(root):return E.tostring(root,encoding='UTF-8',xml_declaration=True)
sheet=xml('xl/worksheets/sheet1.xml'); data=sheet.find(tag('sheetData'))
templates={int(row.get('r')):deepcopy(row) for row in data}
audit=read('stacked-market-audit.json')
assert len(audit)==len(products)==294 and all(a['id']==p['id'] for a,p in zip(audit,products))
for row in list(data):
    if int(row.get('r'))>8:data.remove(row)
def cell(row,col):
    return next(c for c in row if c.get('r').startswith(col))
def value(c,v,formula=None):
    for child in list(c):c.remove(child)
    c.set('t','str' if isinstance(v,str) else 'n')
    if formula is not None:E.SubElement(c,tag('f')).text=formula
    E.SubElement(c,tag('v')).text=str(v)
def put(row,col,v,formula=None):value(cell(row,col),v,formula)
def header(n,s):put(data.find(tag('row')+f'[@r="{n}"]'),'B',s)
total=sum(map(len,offers.values()));multi=sum(len(x)>1 for x in offers.values());available=sum('под заказ' not in o['condition'] for group in offers.values() for o in group.values())
header(3,'Павлодар')
header(5,'8 декабря 2026 года. Закупочная P1 и клубная OVER — с вкладки «Алматы». Цены за штуку, без доставки и платы за выдачу.')
header(6,'Самовывоз и наличие указаны у каждого продавца. Зелёный — OVER дешевле, красный — дороже.')
header(7,f'Из 294 SKU сравнили {len(offers)} · предложений {total} · в наличии {available} · под заказ {total-available} · несколько продавцов у {multi} SKU')
links=sheet.find(tag('hyperlinks'));links.clear()
rels=E.Element('{%s}Relationships'%pr,nsmap={None:pr})
def link(ref,url):
    rid='rId'+str(len(rels)+1)
    E.SubElement(rels,'{%s}Relationship'%pr,Id=rid,Type=rel+'/hyperlink',Target=url,TargetMode='External')
    el=E.SubElement(links,tag('hyperlink'),ref=ref);el.set('{%s}id'%rel,rid)
styles=xml('xl/styles.xml');fmts=styles.find(tag('numFmts'));xfs=styles.find(tag('cellXfs'))
def price_style(seller):
    fmt=max(int(f.get('numFmtId')) for f in fmts)+1
    E.SubElement(fmts,tag('numFmt'),numFmtId=str(fmt),formatCode=f'#,##0" ₸ ({seller})"')
    xf=deepcopy(xfs[40]);xf.set('numFmtId',str(fmt));xfs.append(xf)
    return str(len(xfs)-1)
price_styles={k:price_style(k) for k in sorted({k for a in offers.values() for k in a})}
note_xf=deepcopy(xfs[int(cell(templates[11],'B').get('s'))])
alignment=note_xf.find(tag('alignment'))
if alignment is None:alignment=E.SubElement(note_xf,tag('alignment'))
alignment.set('wrapText','1');note_xf.set('applyAlignment','1')
xfs.append(note_xf);note_style=str(len(xfs)-1)
fmts.set('count',str(len(fmts)));xfs.set('count',str(len(xfs)))
def add(template):
    r=deepcopy(templates[template]);n=int(data[-1].get('r'))+1
    r.set('r',str(n))
    for c in r:c.set('r',re.sub(r'\d+',str(n),c.get('r')))
    data.append(r);return r,n
def section(title):
    r,_=add(9);put(r,'B',title)
def product(i):
    a=audit[i];p=products[i];r,n=add(a['line'])
    put(r,'D',(a['club']-a['p1'])/a['p1'],f'IF(OR(C{n}="",E{n}=""),"n.a.",IFERROR((E{n}-C{n})/C{n},"n.a."))')
    link(f'B{n}',p.get('over_source') or p['url'])
    return r,n
checked=[]
for matched in [True,False]:
    group=None
    for i,p in enumerate(products):
        if bool(offers.get(i))!=matched:continue
        if group!=p['group']:
            group=p['group'];section(group if matched else group+' · без подтверждённой цены')
        r,n=product(i)
        if not matched:continue
        groupoffers=sorted(offers[i].values(),key=lambda x:x['price'])
        for o in groupoffers:
            rr,j=add(11);prc=o['price'];a=audit[i]
            condition=o['condition'].replace('Казахстан, Павлодар, ','').replace('В наличии · в Павлодаре','В наличии').replace('в 1 магазинах','в 1 магазине')
            if len(groupoffers)>1:
                lo=n+1;hi=n+len(groupoffers);label='Мин. · ' if prc==groupoffers[0]['price'] else ''
                put(rr,'B',label+condition,f'IF(F{j}=MIN($F${lo}:$F${hi}),"Мин. · ","")&"{condition.replace(chr(34),chr(34)*2)}"')
            else:put(rr,'B',condition)
            rr.set('ht','30');rr.set('customHeight','1')
            cell(rr,'B').set('s',note_style)
            if o.get('stock_url'):link(f'B{j}',o['stock_url'])
            put(rr,'F',prc);cell(rr,'F').set('s',price_styles[o['seller']]);link(f'F{j}',o['source'])
            put(rr,'G',(prc-a['p1'])/a['p1'],f'IF(OR(C{n}="",F{j}=""),"n.a.",IFERROR((F{j}-C{n})/C{n},"n.a."))')
            put(rr,'H',a['club']-prc,f'IF(OR(E{n}="",F{j}=""),"",E{n}-F{j})')
            put(rr,'I',(a['club']-prc)/prc,f'IF(H{j}="","n.a.",IFERROR(H{j}/F{j},"n.a."))');checked.append((j,n,prc,a['club']-prc))
last=int(data[-1].get('r'))
sheet.find(tag('conditionalFormatting')).set('sqref',f'H9:I{last}')
wb=xml('xl/workbook.xml'); sheets=wb.find(tag('sheets'));new=deepcopy(sheets[0]);new.set('name','Павлодар');new.set('sheetId','2');new.set('{%s}id'%rel,'PavSheet');sheets.append(new)
names=wb.find(tag('definedNames'));el=deepcopy(names[0]);el.set('localSheetId','1');el.text="'Павлодар'!$1:$8";names.append(el)
wbpr=wb.find(tag('bookViews'))
if wbpr is None:wbpr=E.Element(tag('bookViews'));wb.insert(list(wb).index(sheets),wbpr)
if not len(wbpr):E.SubElement(wbpr,tag('workbookView'))
wbpr[0].set('activeTab','1')
relswb=xml('xl/_rels/workbook.xml.rels');E.SubElement(relswb,'{%s}Relationship'%pr,Id='PavSheet',Type=rel+'/worksheet',Target='/xl/worksheets/sheet2.xml')
types=xml('[Content_Types].xml');extra=deepcopy(next(el for el in types if el.get('PartName')=='/xl/worksheets/sheet1.xml'));extra.set('PartName','/xl/worksheets/sheet2.xml');types.append(extra)
for k,obj in [('xl/workbook.xml',wb),('xl/_rels/workbook.xml.rels',relswb),('[Content_Types].xml',types),('xl/worksheets/sheet2.xml',sheet),('xl/worksheets/_rels/sheet2.xml.rels',rels),('xl/styles.xml',styles)]:parts[k]=write(obj)
tmp=w/'pav-checked.xlsx'
with ZipFile(tmp,'w',ZIP_DEFLATED) as z:
    for k,v in parts.items():z.writestr(k,v)
import openpyxl
bk=openpyxl.load_workbook(tmp,data_only=True);sh=bk['Павлодар'];assert bk.sheetnames==['Алматы','Павлодар'] and sh.freeze_panes=='A9' and bk.active.title=='Павлодар'
for j,n,price,delta in checked:
    assert sh[f'F{j}'].hyperlink and sh[f'F{j}'].value==price and sh[f'H{j}'].value==delta and abs(sh[f'I{j}'].value-delta/price)<1e-8
assert len(checked)==total
with ZipFile(tmp) as z,ZipFile(backup) as old:assert z.testzip() is None and z.read('xl/worksheets/sheet1.xml')==old.read('xl/worksheets/sheet1.xml')
bk.close();os.replace(tmp,out)
print(len(offers),total,multi,available,Counter(k for a in offers.values() for k in a),Counter(products[i]['group'] for i in offers))
print('OVER vs verified minimum:', Counter('дешевле' if products[i]['club']<low else 'дороже' if products[i]['club']>low else 'равно' for i,group in offers.items() for low in [min(o['price'] for o in group.values())]))
print('Netac',[(s,o['price'],o['condition']) for s,o in offers.get(104,{}).items()])
