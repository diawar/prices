from over_city_select import w,req,up,html,json,re,base,path
from concurrent.futures import ThreadPoolExecutor
import sys
settings=json.loads((w/'over-city-select.json').read_text(encoding='utf8'))
def price(job, *, storefront_default=False):
    city,sku,url=job
    p=settings[city]
    result={'city':city,'sku':sku,'url':url}
    try:
        request = (req.Request(url) if storefront_default else req.Request(url,headers={
            'User-Agent':'Mozilla/5.0','Cookie':f"current_region={p['ID']}; current_location={p['LOCATION_ID']}"}))
        with req.urlopen(request,timeout=16) as response:
            if up.urlsplit(response.url).path.rstrip('/')!=up.urlsplit(url).path.rstrip('/'):return {**result,'issue':'redirect'}
            d=html.fromstring(response.read().decode('utf8','replace'))
        chooser=[' '.join(x.split()) for x in d.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," js_city_chooser ")]/span[1]/text()') if x.strip()]
        if set(chooser)!={city}:return {**result,'issue':'region','served':chooser}
        title=' '.join(d.xpath('string(//h1)').split())
        if not title:return {**result,'issue':'no product'}
        product_id = up.urlsplit(url).path.rstrip('/').rsplit('/',1)[-1]
        page_ids = d.xpath('//*[contains(concat(" ",@class," ")," product-info ")]/@id')
        if storefront_default and not any(value.rsplit('_',1)[-1] == product_id for value in page_ids):
            return {**result,'issue':'product ID not confirmed'}
        blocks=d.xpath('//*[contains(concat(" ",@class," ")," product-main ")]'
                       '//*[contains(concat(" ",@class," ")," price_group ")]'
                       '[./*[normalize-space(.)="Клубная цена"]]//*[@data-currency="KZT"]/@data-value')
        amounts={int(v) for v in blocks if v.isdigit() and int(v)>0}
        availability = d.xpath('//*[contains(concat(" ",@class," ")," product-main ")]'
                               '//*[not(*) and normalize-space(.)="Нет в наличии"]')
        if len(amounts)!=1:
            if not amounts and availability:
                return {**result,'issue':'no published club price','availability':'Нет в наличии','title':title}
            return {**result,'issue':'no unique regional club price'}
        if availability:
            result['availability']='Нет в наличии'
        return {**result,'price':amounts.pop(),'title':title}
    except (OSError,ValueError,IndexError) as e:return {**result,'issue':str(e)[:100]}
if __name__=='__main__':
    products=json.loads((w/'ast3-p1.json').read_text(encoding='utf8'))
    jobs=[(city,s,products[s]['url']) for s in ('53017','88962371','55399','17459') for city in settings if s in products]
    with ThreadPoolExecutor(3) as ex:
        for v in ex.map(price,jobs):print(v['city'],v['sku'],v.get('price'),v.get('issue',''),v.get('served',''),flush=True)
