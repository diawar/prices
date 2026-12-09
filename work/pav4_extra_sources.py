from pav4_local import *
from urllib.parse import quote
def sku_search():
    row=dict(missing[123],brand='TEAM')
    return scan((123,row))
def sul():
    url='https://www.sulpak.kz/Search?query=651227'
    with urllib.request.urlopen(url,timeout=20) as stream:
        doc=html.fromstring(stream.read().decode('utf-8','replace'));dest=stream.url
    urls=[dest]+[urllib.parse.urljoin(dest,v) for v in doc.xpath('//a[contains(@href,"/g/")]/@href')]
    paths=[p.split('?')[0].split('#')[0].rstrip('/') for p in urls if '/g/' in p and 's70' in p.lower() and 'pro-' not in p.lower() and 'ultra-' not in p.lower() and 'komplekt' not in p.lower()]
    if not paths:return
    u='/'.join(paths[0].split('/')[:5])+'/pavlodar';d=html.fromstring(fetch(u).decode('utf8','replace'))
    print(u,d.xpath('string(//h1)'),[a.get('href') for a in d.xpath('//a[@href]') if '.pdf' in a.get('href').lower() or 'инструкц' in a.text_content().lower()][-5:])
    summary=' '.join(d.xpath('//body//text()[not(ancestor::script or ancestor::style)]')).split()
    print('part number printed on card:',any('RLZ12SE' in v.upper() for v in summary),' / '.join(' '.join(summary).split('в Павлодаре')[1:2])[:90])
if __name__=='__main__':
    print('123',sku_search(),flush=True);sul()
