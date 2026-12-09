from pav4_white import *
u=base+'/offer/protsessor-amd-ryzen-5-7500f-am5-oem/'
c=base+'/pavlodar/offers/protsessory/'
if __name__=='__main__':
    get(c)
    get(c+'?ajax=y&instock=on',True)
    for link in [u,u.replace('/offer/','/pavlodar/offer/'),u+'?city=pavlodar',c]:
        try:
            d=read_doc(link)
            if link==u:(w/'pav4-card-city.html').write_bytes(html.tostring(d,encoding='utf-8'))
            print(link,d.xpath('string(//title)'),[txt(e)[:420] for e in d.xpath('//*['+xclass('bxe-store-list')+']')], [txt(e)[:150] for e in d.xpath('//input[@name="instock"]/..')],flush=True)
            sel=d.xpath('//*[contains(@class,"city") and string-length(normalize-space(text()))<20 and normalize-space(text())="Павлодар"]')
            print([(x.tag,x.get('class')) for x in sel[:5]])
            if '/pavlodar/offer/' in link:(w/'pav4-regional.html').write_bytes(html.tostring(d,encoding='utf8'))
        except Exception as ex:print(str(ex)[:80])
