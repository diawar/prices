import json,re,os,sys
from pathlib import Path
from copy import deepcopy
from collections import Counter,defaultdict
from zipfile import ZipFile,ZIP_DEFLATED
from lxml import etree as E
from openpyxl import load_workbook
w=Path(__file__).resolve().parent
src=w.parent/'outputs'/'OVER — цены в наличии в Павлодаре.xlsx'
read=lambda n:json.loads((w/(n+'.json')).read_text(encoding='utf8'))
items=read('extended-almaty-data')['rows']
audit=read('stacked-market-audit')
groups=defaultdict(dict)
for o in read('astana-kas')+read('astana-kas-extra'):
    i=o['i'];s=o['seller'];detail=(o['title']+' '+o['offer_title']).lower()
    if i==131 and ('sxs1000r' in detail or ' red' in detail):continue
    if i==221 and ('white' in detail or 'белый' in detail):continue
    if i==256 and 'bhr6359eu' not in detail:continue
    if i==273 and 'черный' in detail:continue
    seller={'18430177':'Technodom','Sulpak':'Sulpak','BELVETER':'Белый Ветер'}.get(o['mid'],s)
    if i==151 or i==275 or (seller in groups[i] and groups[i][seller]['price']<=o['price']):continue
    groups[i][seller]=dict(o,seller=seller)
for o in read('astana-direct'):groups[o['i']][o['seller']]=o
for o in read('ast2-final'):
    assert o['i'] in groups and o['seller'] not in groups[o['i']]
    groups[o['i']][o['seller']]=o
catalog_mode='--catalog' in sys.argv
if catalog_mode:
    additions=read('ast3-reviewed')
    by_sku={str(p['sku']):i for i,p in enumerate(items)}
    for sku,v in additions.items():
        i=by_sku.get(sku)
        if i is None:
            i=len(items);by_sku[sku]=i;items.append(v);audit.append({'p1':v['p1'],'club':v['club']})
        elif i not in groups:
            audit[i]={'p1':v['p1'],'club':v['club']}
            items[i]={**items[i],'url':v['url'],'over_source':v['url'],'title':v['title'],'price_source':v['price_source']}
        for o in v['offers']:
            if o['seller'] not in groups[i]:groups[i][o['seller']]=o
with ZipFile(src) as z:parts={k:z.read(k) for k in z.namelist()}
def parse(k):return E.fromstring(parts[k])
def save(k,x):parts[k]=E.tostring(x,encoding='UTF-8',xml_declaration=True)
main='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
rel='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
pk='http://schemas.openxmlformats.org/package/2006/relationships'
def tag(s):return '{'+main+'}'+s
def col(row,c):return next(v for v in row if v.get('r').startswith(c))
def value(row,c):return col(row,c).findtext(tag('v'))
def put(row,c,v,formula=None):
    cell=col(row,c)
    for elem in list(cell):cell.remove(elem)
    cell.set('t','str' if isinstance(v,str) else 'n')
    if formula:E.SubElement(cell,tag('f')).text=formula
    E.SubElement(cell,tag('v')).text=str(v)
sheetkey='xl/worksheets/sheet2.xml';relkey='xl/worksheets/_rels/sheet2.xml.rels'
pav=parse(sheetkey);pavrel=parse(relkey);ast=deepcopy(pav)
rows=pav.find(tag('sheetData'));old={int(r.get('r')):r for r in rows}
start=next(n for n,r in old.items() if 'без подтверждённой цены' in (value(r,'B') or ''))
assert sum(bool(value(r,'E')) for n,r in old.items() if n>=start)==124
assert not any(value(r,'F') for n,r in old.items() if n>=start)
for n,r in old.items():
    if n>=start:rows.remove(r)
links=pav.find(tag('hyperlinks'));removed=set()
for h in list(links):
    if int(re.search(r'\d+',h.get('ref'))[0])>=start:
        removed.add(h.get('{'+rel+'}id'));links.remove(h)
for ref in list(pavrel):
    if ref.get('Id') in removed:pavrel.remove(ref)
pav.find(tag('conditionalFormatting')).set('sqref',f'H9:I{start-1}')
put(old[7],'B',value(old[7],'B').replace('Из 294 SKU сравнили 170','Товаров с ценами: 170'))
save(sheetkey,pav);save(relkey,pavrel)
data=ast.find(tag('sheetData'));links=ast.find(tag('hyperlinks'));links.clear()
newrels=E.Element('{'+pk+'}Relationships',nsmap={None:pk})
def link(ref,url,tooltip=None):
    rid=f'rId{len(newrels)+1}';h=E.SubElement(links,tag('hyperlink'),ref=ref);h.set('{'+rel+'}id',rid)
    E.SubElement(newrels,'{'+pk+'}Relationship',Id=rid,Type=rel+'/hyperlink',Target=url,TargetMode='External')
    if tooltip:h.set('tooltip',tooltip)
for row in list(data):
    if int(row.get('r'))>8:data.remove(row)
def header(n,text):put(data.find(tag('row')+f'[@r="{n}"]'),'B',text)
count=sum(map(len,groups.values()));multi=sum(len(g)>1 for g in groups.values())
header(3,'Астана')
header(5,'8 декабря 2026 года. Закупочная P1 и клубная OVER — из вкладки «Алматы». Цены за штуку, без доставки.')
header(6,'Наличие в Астане. На Kaspi считаются витрины продавцов, у них могут совпадать склады. Зелёный — OVER дешевле, красный — дороже.')
header(7,f'Товаров с ценами: {len(groups)} из {len(items)} · предложений в наличии: {count} · несколько продавцов у {multi} SKU')
if catalog_mode:
    header(4,'Пометка «P1» у клубной цены — priceBonus по SKU. Остальные клубные цены — с витрины OVER.')
    header(5,'8 декабря 2026 года. Каталог OVER · закупочная P1 с НДС, склады Алматы · клубная цена за штуку · доставка отдельно.')
    header(7,f'В каталоге OVER: {len(read("ast3-p1")):,} SKU · с предложениями в Астане: {len(groups)} · предложений: {count} · несколько продавцов у {multi} SKU'.replace(',',' '))
styles=parse('xl/styles.xml');fmts=styles.find(tag('numFmts'));xfs=styles.find(tag('cellXfs'))
def seller_style(s):
    fmtcode='#,##0" ₸ ('+s.replace('"','""')+')"'
    fmt=next((f.get('numFmtId') for f in fmts if f.get('formatCode')==fmtcode),None)
    if fmt is not None:
        for n,xf in enumerate(xfs):
            if xf.get('numFmtId')==fmt:return str(n)
    fmt=str(max(int(f.get('numFmtId')) for f in fmts)+1)
    E.SubElement(fmts,tag('numFmt'),numFmtId=fmt,formatCode=fmtcode)
    xf=deepcopy(xfs[int(col(old[11],'F').get('s'))]);xf.set('numFmtId',fmt);xfs.append(xf)
    return str(len(xfs)-1)
price_styles={s:seller_style(s) for s in {s for g in groups.values() for s in g}}
if catalog_mode:
    fmtid=str(1+max(int(f.get('numFmtId')) for f in fmts))
    E.SubElement(fmts,tag('numFmt'),numFmtId=fmtid,formatCode='#,##0" ₸ · P1"')
    xf=deepcopy(xfs[int(col(old[10],'E').get('s'))]);xf.set('numFmtId',fmtid);xf.set('applyNumberFormat','1');xfs.append(xf)
    club_p1_style=str(len(xfs)-1)
xfs.set('count',str(len(xfs)));fmts.set('count',str(len(fmts)));save('xl/styles.xml',styles)
last=8
def append(n):
    global last
    row=deepcopy(old[n]);last+=1;row.set('r',str(last))
    for c in row:c.set('r',re.sub(r'\d+',str(last),c.get('r')))
    data.append(row);return row,last
group=None;checks=[]
entries=list(enumerate(items))
if catalog_mode:
    order={g:n for n,g in enumerate(dict.fromkeys(p['group'] for p in items))}
    entries.sort(key=lambda v:order[v[1]['group']])
for i,p in entries:
    if i not in groups:continue
    if group!=p['group']:
        group=p['group'];r,_=append(9);put(r,'B',group)
    r,n=append(10);a=audit[i];purchase=a['p1'];club=a['club'];art=p['article']
    put(r,'B',p['title'] if art.casefold() in p['title'].casefold() else f"{p['title']} ({art})")
    put(r,'C',purchase if purchase else 'н/д');put(r,'E',club);put(r,'D',(club-purchase)/purchase if purchase else 'н/д',f'IFERROR((E{n}-C{n})/C{n},"н/д")')
    source=p.get('price_source')
    if catalog_mode and source=='P1 · priceBonus':col(r,'E').set('s',club_p1_style)
    hint=('Клубная цена: '+source) if source else None
    link(f'B{n}',p.get('over_source') or p['url'],hint);offers=sorted(groups[i].values(),key=lambda o:(o['price'],o['seller']))
    for o in offers:
        r,j=append(11);price=o['price'];note=o['condition']
        if len(offers)>1:
            f=f'IF(F{j}=MIN($F${n+1}:$F${n+len(offers)}),"Мин. · ","")&"'+note.replace('"','""')+'"'
            put(r,'B',('Мин. · ' if price==offers[0]['price'] else '')+note,f)
        else:put(r,'B',note)
        put(r,'F',price);col(r,'F').set('s',price_styles[o['seller']]);link(f'F{j}',o['source'])
        put(r,'G',(price-purchase)/purchase if purchase else 'н/д',f'IFERROR((F{j}-C{n})/C{n},"н/д")')
        put(r,'H',club-price,f'E{n}-F{j}');put(r,'I',(club-price)/price,f'IFERROR(H{j}/F{j},"n.a.")')
        checks.append((j,price,club-price,o['source']))
ast.find(tag('conditionalFormatting')).set('sqref',f'H9:I{last}')
save(sheetkey.replace('2.xml','3.xml'),ast);save(relkey.replace('2.xml','3.xml'),newrels)
book=parse('xl/workbook.xml');sheets=book.find(tag('sheets'));node=deepcopy(sheets[-1]);node.set('name','Астана');node.set('sheetId','3');node.set('{'+rel+'}id','AstanaSheet');sheets.append(node)
names=book.find(tag('definedNames'));node=deepcopy(names[-1]);node.set('localSheetId','2');node.text="'Астана'!$1:$8";names.append(node)
book.find(tag('bookViews'))[0].set('activeTab','2');save('xl/workbook.xml',book)
rs=parse('xl/_rels/workbook.xml.rels');E.SubElement(rs,'{'+pk+'}Relationship',Id='AstanaSheet',Type=rel+'/worksheet',Target='/xl/worksheets/sheet3.xml');save('xl/_rels/workbook.xml.rels',rs)
ct=parse('[Content_Types].xml');node=deepcopy(next(x for x in ct if x.get('PartName')=='/xl/worksheets/sheet2.xml'));node.set('PartName','/xl/worksheets/sheet3.xml');ct.append(node);save('[Content_Types].xml',ct)
tmp=w/'astana-verified.xlsx'
with ZipFile(tmp,'w',ZIP_DEFLATED) as z:
    for k,v in parts.items():z.writestr(k,v)
b=load_workbook(tmp,data_only=True);assert b.sheetnames==['Алматы','Павлодар','Астана'] and b.active.title=='Астана'
for j,price,diff,url in checks:
    sh=b.active;assert (sh[f'F{j}'].value,sh[f'H{j}'].value,sh[f'F{j}'].hyperlink.target)==(price,diff,url)
assert len(checks)==count and b['Павлодар'].max_row==start-1
b.close()
report=src.with_name('OVER — сравнение цен по городам.xlsx')
if '--preview' in sys.argv:report=w/'ast3-staging.xlsx'
os.replace(tmp,report)
print('Astana',len(groups),count,multi,Counter(s for g in groups.values() for s in g))
