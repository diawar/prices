from pav3_probe import *
from urllib.parse import urlencode
city='551010000'
def product_offers(sku,referer):
    return json.loads(fetch('https://kaspi.kz/yml/offer-view/offers/'+sku,{'cityId':city,'id':sku,'limit':50,'page':0,'product':{'brand':'','categoryCodes':[]},'sortOption':'PRICE','filters':{}},{'Content-Type':'application/json','Referer':referer}))
if __name__=='__main__':
    u='https://kaspi.kz/shop/p/kingston-snv3s-1000g-1000-gb-123793481/?c='+city
    try:
        r=product_offers('123793481',u)
        (w/'pav3-kas-off.json').write_text(json.dumps(r,ensure_ascii=False),encoding='utf8')
        print(str(r)[:4000])
    except Exception as e:print(e)
