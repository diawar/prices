from common_direct_check import *
from pav4_white import op,base as whitebase
from pav4_local import full
from urllib.parse import urlencode
import html as entity
kas=[x for l in (w/'common_stock_check.jsonl').read_text(encoding='utf8').splitlines() for x in json.loads(l)['offers']]
maybe={'88920793':'17200010359','88917838':'17200007309','88949069':'17200020309','88915123':'30000006832'}
def details(o):
    r=rows[str(o['i'])];d=html.fromstring(fetch(o['source']).decode('utf8','replace'));a=r['article']
    data=d.xpath('//*[@id="SpecificationsListComponent"]//dd[contains(@class,"spec-definition")]//text()')
    desc=[entity.unescape(json.loads(z).get('description','')) for z in d.xpath('//script[@type="application/ld+json"]/text()') if '"Product"' in z]
    matches=[t for t in data+desc if re.search(re.escape(a),t,re.I)]
    return dict(sku=str(o['i']),matches=[str(v)[:1000] for v in matches],source=o['source'],sample=' '.join(data+desc)[-400:])
if __name__=='__main__':
    new=[]
    for o in kas:
        if maybe.get(str(o['i']))==o['seller_sku']:
            try:new.append(details(o))
            except Exception as e:print(type(e).__name__)
    (w/'common_master_specs.json').write_text(json.dumps(new,ensure_ascii=False),encoding='utf8')
    jobs2=set()
    for r in rows.values():
        art=r['article']
        for f in w.glob('pav4-cat-*.json'):
            for url,v in json.loads(f.read_text(encoding='utf8')).items():
                if full(v[0],art):jobs2.add((r['sku'],url.split('?')[0]+'?city=pavlodar'))
    for s,us in jobs.items():
        for u in us:
            if 'shop.kz/pavlodar/offer/' in u:jobs2.add((s,u.replace('/pavlodar/offer/','/offer/')+'?city=pavlodar'))
    with concurrent.futures.ThreadPoolExecutor(3) as ex,(w/'common_white_more.jsonl').open('w',encoding='utf8') as f:
        for v in ex.map(check,jobs2):f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush()
