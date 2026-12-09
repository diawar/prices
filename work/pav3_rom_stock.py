from pav3_rom import *
def run(entry):
    i,row=entry;art=row['article']
    matches=search(art)
    for pid in list(matches)[:5]:
        url=base+'index.php?route=product/product&product_id='+pid
        d=doc(url)
        def val(xpath):return ' '.join(d.xpath('string(('+xpath+')[1])').split())
        model=val('//*[@itemprop="model"]');title=val('//h1')
        if model.casefold()!=art.casefold():continue
        if not val('//*[@itemprop="availability"]/@href').endswith('/InStock'):continue
        qty=val('//*[@class="stock-quantity_success"]')
        if not qty.isdigit() or int(qty)<1 or val('//*[@class="stock_status_success"]').lower()!='есть в наличии':continue
        if val('//*[@itemprop="priceCurrency"]/@content')!='KZT':continue
        price=int(float(val('//*[@itemprop="price"]/@content')))
        if price<=0:continue
        return dict(i=i,title=title,seller='РОМ',price=price,source=url,condition=f'В наличии · {qty} шт. · ул. Академика Сатпаева, 36',stock_url=base+'delivery',model=model)
def checked(entry):
    for attempt in range(2):
        try:return run(entry)
        except Exception as e:
            if attempt:print('error',entry[0],str(e)[:80],flush=True)
if __name__=='__main__':
    out=[]
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        for n,o in enumerate(pool.map(checked,enumerate(rows)),1):
            if o:out.append(o);print(o['i'],o['model'],o['price'],o['condition'],flush=True)
            if o or n==len(rows):(w/'pav3-rom.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
