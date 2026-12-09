from dec9_threshold_p1 import query,w
from over_regional_cards import settings,req,html
import json
from concurrent.futures import ThreadPoolExecutor
r=query(['88914886'])[0]
print('P1 fields',list(r))
print('pricing details',[(k,str(v)[:280]) for k,v in r.items() if any(z in k.lower() for z in ('bonus','loan','margin','fixed','discount','coefficient','markup','extra','calc'))])
u='https://over-shop.kz/catalog/komplektuyushchie_pk/protsessory/protsessory_amd/43089/'
def check(city):
    p=settings[city];q=req.Request(u,headers={'User-Agent':'Mozilla/5.0','Cookie':f"current_region={p['ID']}; current_location={p['LOCATION_ID']}"})
    try:
        with req.urlopen(q,timeout=22) as rr:d=html.fromstring(rr.read().decode('utf8','replace'))
        active=d.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," js_city_chooser ")]/span[1]/text()')
        assert {x.strip() for x in active}=={city}
        h=d.xpath('//h1')[0];ls=[' '.join(t.split()) for t in h.xpath('following::text()[not(ancestor::script or ancestor::style)]') if t.strip()]
        return city,{k:int(ls[ls.index(k)+1].replace(' ','')) for k in ('Онлайн цена','Клубная цена')}
    except (OSError,ValueError,IndexError,AssertionError) as e:return city,{'error':str(e)}
with ThreadPoolExecutor(3) as pool:v=dict(pool.map(check,settings))
print('OVER',v);(w/'dec9-7500f-site.json').write_text(json.dumps(v,ensure_ascii=False),encoding='utf8')
