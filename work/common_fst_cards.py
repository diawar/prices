from pav3_probe import fetch,w,json,html
def content(u):
    d=html.fromstring(fetch(u).decode('utf8','replace'));q=d.xpath('//*[@id="content"]')
    if not q:return ''
    return ' '.join(x.strip() for x in q[0].xpath('.//text()[not(ancestor::script or ancestor::style)]') if x.strip())
offers=[]
for l in (w/'common_fst.jsonl').read_text(encoding='utf8').splitlines():
    v=json.loads(l)
    for title,u in v.get('hits',[]):
        text=content(u);offers.append(dict(sku=v['sku'],url=u,title=title,text=text[:2600]))
        print(v['sku'],text[:750])
(w/'common_fst_cards.json').write_text(json.dumps(offers,ensure_ascii=False),encoding='utf8')
