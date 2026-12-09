from ast3_search import *
from pav4_white import get,read_doc
get('https://shop.kz/astana/offers/protsessory/')
for slug in ['kolonki-microlab-g100bt-2-1-black','protsessor-amd-ryzen-5-7500f-am5-oem']:
    for u in ['https://shop.kz/offer/'+slug+'/?city=astana','https://shop.kz/astana/offer/'+slug+'/']:
        for mode,d in [('cookie',read_doc(u)),('direct',doc(fetch(u)))]:
            title=d.xpath('string(//h1)');blocks=d.xpath('//*['+xclass('bxe-store-list')+']/div');print(slug[:16],u[15:25],mode,title,len(blocks),[txt(b[0])[:65] for b in blocks[:2]],flush=True)
