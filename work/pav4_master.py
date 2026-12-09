from pav4_white import *
from pav3_probe import fetch
raw=json.loads((w/'pav4-local-candidates.json').read_text(encoding='utf8'))
def selected(o):
    return any(o['i']==i and full(o['title'],model) for i,model in [(182,'MK120'),(211,'C270'),(235,'S70 Roller'),(238,'K10 Flex Reach'),(240,'E30 Ultra')])
def detail(o):
    u=o['source'];d=html.fromstring(fetch(u).decode('utf8','replace'));art=missing[o['i']]['article']
    data=d.xpath('//*[@id="SpecificationsListComponent"]//dd[contains(@class,"spec-definition")]/text()')
    desc=[json.loads(z).get('description','') for z in d.xpath('//script[@type="application/ld+json"]/text()') if '"Product"' in z][:1]
    ident=[s for s in data+desc if full(s,art)]
    return dict(o,ident=ident,specs=data)
if __name__=='__main__':
    elig=[o for o in raw if selected(o)]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:out=list(pool.map(detail,elig))
    (w/'pav4-kas-details.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
    print([(o['i'],o['seller'],len(o['ident'])) for o in out])
