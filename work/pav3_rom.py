from pav3_probe import *
from urllib.parse import urlencode
rows=json.loads((w/'extended-almaty-data.json').read_text(encoding='utf8'))['rows']
base='https://firmarom.kz/'
def doc(u):return html.fromstring(fetch(u).decode('utf8','replace'))
def product(u):return re.search(r'[?&]product_id=(\d+)',u)
def textv(el):return ' '.join(el.text_content().split())
def search(q):
    u=base+'index.php?'+urlencode({'route':'product/search','search':q})
    d=doc(u); r={}
    for a in d.xpath('//div[@id="content"]//a[@href]'):
        if (m:=product(a.get('href'))) and textv(a) and len(textv(a))>7:r[m[1]]=textv(a)
    return r
if __name__=='__main__':
    for q in ['910-003357','B100','TL-WN725N','SNV3S/1000G','Archer','Logitech']:
        print(q,search(q),flush=True)
    with concurrent.futures.ThreadPoolExecutor(4) as pool:list(pool.map(go,[('romsample',base+'index.php?route=product/product&product_id=2120'),('romdelivery',base+'delivery'),('romcontact',base+'contact/'),('rommap',base+'index.php?route=feed/google_sitemap')]))
