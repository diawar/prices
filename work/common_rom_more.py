from common_stock_check import rows,w,json
from pav3_rom import search,doc,base
from concurrent.futures import ThreadPoolExecutor
import re
cues={'54596':'KC3000','88943012':'AENO','88946524':'QE50Q8F','39976':'Facecam','88920793':'Brio 100','49573':'C260','88936752':'WINDFORCE','88950801':'My Passport','59043':'Expansion','88910701':'XS1000','88928736':'XS1000','88917838':'Pro X 2','88911248':'Cloud III','88949069':'PRO X SE','88953769':'EarPods','88915123':'G PRO','88948372':'G413','88944559':'OCC401','88935680':'Pulsefire Haste 2','43745':'USB-N10','44040':'MW300UM','50651':'T3U','88944249':'TX10UB','36805':'WN821N','52482':'330HP'}
def norm(s):return ' '.join(s.casefold().split())
def search_one(s):
    r=rows[s];a=r['article'];found=[];tosee={}
    try:
        for q in dict.fromkeys([a,cues[s]]):tosee.update(search(q))
        for pid,lab in tosee.items():
            if not any(x.casefold() in lab.casefold() for x in (a,cues[s])):continue
            url=base+'index.php?route=product/product&product_id='+pid;d=doc(url)
            def val(x):return ' '.join(d.xpath('string(('+x+')[1])').split())
            model=val('//*[@itemprop="model"]');title=val('//h1')
            if norm(model)!=norm(a) and not (s=='49573' and norm(model)=='c260' and 'rapoo' in title.lower()):continue
            qty=val('//*[@class="stock-quantity_success"]')
            if not val('//*[@itemprop="availability"]/@href').endswith('/InStock') or not qty.isdigit() or int(qty)<=0 or val('//*[@class="stock_status_success"]').lower()!='есть в наличии':continue
            if val('//*[@itemprop="priceCurrency"]/@content')!='KZT':continue
            price=int(float(val('//*[@itemprop="price"]/@content')))
            if price>0:found.append(dict(seller='РОМ',price=price,url=url,title=title,model=model,condition='Самовывоз · Павлодар, ул. Академика Сатпаева, 36'))
        return dict(sku=s,results=found)
    except Exception as e:return dict(sku=s,results=found,issue=str(e)[:85])
if __name__=='__main__':
    assert 'г.Павлодар' in doc(base+'delivery').text_content()
    with ThreadPoolExecutor(3) as ex,(w/'common_rom_more.jsonl').open('w',encoding='utf8') as f:
        for v in ex.map(search_one,rows):f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush()
