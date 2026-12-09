from pav3_probe import *
urls={'segmap':'https://kazpar.kz/sitemap.xml','seg':'https://kazpar.kz/product/700002-ssd-kingston-snv3s-1000g-1000-gb','timmap':'https://timing.kz/sitemap.xml','tim':'https://timing.kz/catalog/komplektuyushchie-dlya-pk-i-noutbukov/','byte':'https://bytebox.kz/catalog/protsessory/599/','eco':'https://eco-energy.kz/p133081021-protsessor-cpu-intel.html','bost':'https://bostantech.kz/astana/catalog/kompyutery-i-komplektuyuschie/komplektuyuschie-dlya-pk/brand-intel/'}
def probe(v):
    k,u=v
    try:
        b=fetch(u);(w/('ast2-'+k+'.html')).write_bytes(b)
        if k.endswith('map'):
            print(k,len(b),b[:240],flush=True);return
        d=html.fromstring(b.decode('utf8','replace'));t=[' '.join(x.split()) for x in d.xpath('//body//text()[not(ancestor::style or ancestor::script)]') if x.strip()]
        print(k,len(b),[x[:150] for x in t if re.search('склад|самовывоз|в наличии|адрес',x,re.I)][:19],flush=True)
    except Exception as e:print(k,str(e),flush=True)
if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(5) as pool:list(pool.map(probe,urls.items()))
