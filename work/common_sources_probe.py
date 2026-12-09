from common_catalog_lookup import *
from lxml import etree
from urllib.error import HTTPError
r=next(v for v in rows if v['sku']=='54596')
for u in [base+'/sku.xml',r['url'],base+'/ajax/form.php?'+up.urlencode({'form_id':'fast_view','iblock_id':'23','id':r['url'].rstrip('/').split('/')[-1],'item_href':up.urlsplit(r['url']).path})]:
    try:
        reg=settings['Астана'];q=req.Request(u,headers={'User-Agent':'Mozilla/5.0','Cookie':f"current_region={reg['ID']}; current_location={reg['LOCATION_ID']}",'Referer':r['url']})
        with req.urlopen(q,timeout=25) as resp:body=resp.read()
        if u.endswith('.xml'):
            d=etree.fromstring(body);urls={k.findtext('sku'):k.findtext('url') for k in d};print('URL changes',[(x['sku'],urls.get(x['sku'])) for x in rows if urls.get(x['sku'])!=x['url']][:10])
            (w/'common_fresh_catalog.json').write_text(json.dumps({x['sku']:urls.get(x['sku']) for x in rows}),encoding='utf8')
        else:
            d=html.fromstring(body.decode('utf8','replace'));print('OK',u,len(body),d.xpath('string(//h1)')[:80],'Клубная цена' in d.text_content())
    except HTTPError as e:print(u,e.code,e.read(300).decode('utf8','replace'))
    except Exception as e:print(str(e)[:150])
