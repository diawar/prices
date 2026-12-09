from pav_collect import *
d=BeautifulSoup((w/'pav-index-wh').read_bytes(),'lxml')
for x in d.select('script[src]'):
    src=x['src']
    if '/page_' not in src and '/template_' not in src:continue
    r=get(urljoin('https://shop.kz',src))
    if r:
        s=r.text
        print([s[max(0,m.start()-35):m.end()+2800] for m in re.finditer('setInStock',s,re.I)][:3],flush=True)
