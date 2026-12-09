from pav4_white import *
u='https://shop.kz/offer/protsessor-amd-ryzen-5-7500f-am5-oem/'
s=get(u).decode('utf8','replace');(w/'pav4-7500.html').write_text(s,encoding='utf8')
for k in ['Наличие в магазинах','stock.php','shops.php','Павлодар 1','наличие товара','quantity','getStore','getAvailability','stockTab','stores.php','data-product-id','store-quantity']:
    mm=list(re.finditer(k,s,re.I))
    print(k,len(mm),[s[m.start()-125:m.end()+155] for m in mm[:2]],flush=True)
