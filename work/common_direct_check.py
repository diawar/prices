from common_stock_check import rows,w,db
from pav3_probe import fetch
from pav4_white import get,txt,xclass,full
from openpyxl import load_workbook
from lxml import html
import re,json,concurrent.futures
from urllib.parse import urlsplit,urljoin,quote,unquote
from collections import defaultdict
jobs=defaultdict(set)
for l in (w/'ast3-td.jsonl').read_text(encoding='utf8').splitlines():
    s,u=json.loads(l)['job']
    if s in rows:jobs[s].add(u.replace('/astana/','/pavlodar/'))
jobs['50651'].add('https://www.technodom.kz/pavlodar/p/besprovodnoj-usb-adapter-tp-link-archer-t3u-248698')
ref={v['url']:s for s,v in rows.items()}
book=load_workbook(next((w.parent/'outputs').glob('*подтверждённым*.xlsx')),data_only=True)
for sheet in book:
    s=None
    for b,_,__,e,f in list(sheet.values)[:0]:pass
    for row in sheet.iter_rows(min_row=9,max_col=6):
        b,e,f=row[1],row[4],row[5]
        if b.hyperlink and e.value is not None:s=ref.get(b.hyperlink.target)
        if s and f.hyperlink:
            u=f.hyperlink.target;h=urlsplit(u).hostname
            if h=='www.technodom.kz':jobs[s].add('https://www.technodom.kz/pavlodar/p/'+u.split('/p/')[-1])
            if h=='shop.kz':jobs[s].add('https://shop.kz/pavlodar/offer/'+u.split('/offer/')[-1].split('?')[0])
            if h=='www.sulpak.kz' and '/g/' in u:jobs[s].add('/'.join(u.split('?')[0].split('/')[:5])+'/pavlodar')
            if h=='ravelin.kz':jobs[s].add(u)
def check(j):
    s,u=j;r=rows[s];h=urlsplit(u).hostname;art=r['article']
    out=dict(sku=s,url=u)
    try:
        raw=fetch(quote(u,safe=':/%?=&')).decode('utf8','replace')
        d=html.fromstring(raw);tt=' '.join(d.xpath('string(//h1)').split())
        if h=='www.technodom.kz':
            pp=json.loads(d.xpath('string(//script[@id="__NEXT_DATA__"])'))['props']['pageProps']
            p=pp['initialState']['productInfoStore']['productInfo'];tt=p['title']
            shops=[x['address'] for x in pp.get('stockPoints') or [] if re.search(r'(^|,\s*)Павлодар\s*,',x.get('address','')) and (x.get('stock') or 0)>0]
            if not shops or not p['isAvailable']:return dict(out,status='Нет местного остатка')
            price=p['price'];seller='Technodom';stock=shops[0]
        elif h=='ravelin.kz':
            model=d.xpath('//*[contains(@class,"sc-product-info-item")][contains(.,"Модель:")]')
            if model:tt+=' '+txt(model[0])
            shops=[txt(el) for el in d.xpath('//*[contains(@class,"product-stock")]//*[contains(@class,"stock-row")]') if re.search(r'Павлодар\s*:\s*[1-9]\d*\s*шт',txt(el),re.I)]
            if not shops:return dict(out,status='Нет местного остатка')
            price=d.xpath('string((//*[contains(@class,"sc-module-price-box")]//*['+xclass('sc-module-price')+'])[1])');seller='Равелин Group';stock=shops[0]
        elif h=='shop.kz':
            shops=[txt(el[0]) for el in d.xpath('//*['+xclass('bxe-store-list')+']/div') if len(el) and re.search(r'г\.\s*Павлодар\s*,',txt(el[0]),re.I)]
            if not shops:return dict(out,status='Нет местного остатка')
            price=d.xpath('string((//*[normalize-space(text())="Цена в интернет-магазине"]/../*['+xclass('dotted-item__value')+'])[1])');seller='Белый Ветер';stock=shops[0]
        elif h=='www.sulpak.kz':
            text=' '.join(' '.join(d.xpath('//body//text()[not(ancestor::script or ancestor::style)]')).split())
            m=re.search(r'Есть в наличии в Павлодаре в ([1-9]\d*) магазин',text)
            if not m:return dict(out,status='Нет местного остатка')
            price=d.xpath('string((//*['+xclass('product__price')+'])[1])');seller='Sulpak';stock='Магазинов в Павлодаре: '+m[1]
        if 'уцен' in tt.lower() or 'sn:' in tt.lower():return out
        price=int(re.sub(r'\D','',str(price))) if isinstance(price,str) else int(price)
        if price>0:return dict(out,price=price,seller=seller,title=tt,condition=stock)
        return out
    except Exception as e:return dict(out,issue=str(e)[:100])
if __name__=='__main__':
    with (w/'common_direct_check.jsonl').open('w',encoding='utf8') as f,concurrent.futures.ThreadPoolExecutor(5) as ex:
        for v in ex.map(check,[(s,u) for s,us in jobs.items() for u in us]):f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush()
