from pav_collect import *
urls={'rav':'https://ravelin.kz/index.php?route=product/search&search=SNV3S%2F1000G','fst':'https://shop.fst.kz/index.php?route=product/search&search=TL-WN725N','dev':'https://devex.kz','fora':'https://fora.kz','alser':'https://alser.kz','halyk':'https://halykmarket.kz/pavlodar/category/komplektuyushie','mech':'https://www.mechta.kz/section/myshi/logitech/','dns':'https://www.dns-shop.kz/shops/pavlodar/','smart':'https://smartshop.kz/contacts','rc':'https://ravelin.kz/contact-us'}
def probe(pair):
    key,url=pair
    try:
        r=client.get(url,timeout=15);d=BeautifulSoup(r.content,'lxml');(w/('pav2-'+key+'.html')).write_bytes(r.content)
        print(key,r.status_code,len(r.content),str(r.url),[x[:130] for x in d.stripped_strings if re.search('SNV3|TL-WN725N|Павлодар',x,re.I)][:8],flush=True)
    except Exception as e:print(key,str(e)[:100],flush=True)
if __name__=='__main__':
    with ThreadPoolExecutor(6) as pool:list(pool.map(probe,urls.items()))
