from pav2_probe import *
d=BeautifulSoup((w/'pav2-rav.html').read_bytes(),'lxml')
rav=next(a['href'].split('?')[0] for a in d.select('a[href]') if 'SNV3S/1000G M.2' in a.text)
d=BeautifulSoup((w/'pav2-halyk.html').read_bytes(),'lxml')
hal=next(urljoin('https://halykmarket.kz',a['href']) for a in d.select('a[href]') if 'SNV3S' in a.text)
more={'ravdetail':rav,'haldetail':hal,'otv':'https://pavlodar.otvertka.kz/contacts','hsearch':'https://halykmarket.kz/pavlodar/search?query=SNV3S%2F1000G','ravships':'https://ravelin.kz/delivery','alsprod':'https://alser.kz/search?q=SNV3S%2F1000G','rmap':'https://ravelin.kz/sitemap.xml','smarket':'https://pavlodar.alfa.kz/stores'}
with ThreadPoolExecutor(6) as pool:list(pool.map(probe,more.items()))
