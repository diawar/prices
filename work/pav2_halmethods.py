from pav_collect import *
d=BeautifulSoup((w/'pav2-haldetail.html').read_bytes(),'lxml');directory=w/'pav2-hal-modules';directory.mkdir(exist_ok=True)
urls={urljoin('https://halykmarket.kz',x['href']) for x in d.select('link[rel=modulepreload][href]')}
def run(u):
    r=get(u)
    if r and re.search('(?:/offers|/pickup|merchants/|/merchant|offer/list|offerList|pickupPoints|pickupAddress)',r.text,re.I):
        (directory/u.rsplit('/',1)[1]).write_text(r.text,encoding='utf-8')
        links=set(re.findall(r'["`\']([/][^"`\']{0,130}(?:merchant|offer|pickup)[^"`\']{0,140})["`\']',r.text,re.I))
        print(u.split('/')[-1],sorted(links)[:9],flush=True)
with ThreadPoolExecutor(6) as pool:list(pool.map(run,urls))
