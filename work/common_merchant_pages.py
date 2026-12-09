from common_direct_check import *
links={
    '39976':'web-kamera-genius-facecam-1000x-35911',
    '88910701':'vneshnij-ssd-1tb-kingston-sxs1000-1000g-276791',
    '88948372':'igrovaya-klaviatura-logitech-g413-tkl-se-tactile-switch-920-010447-262451',
    '88920793':'web-kamera-logitech-brio-100-fhd-off-white-273508',
    '50651':'besprovodnoj-usb-adapter-tp-link-archer-t3u-248698'}
def td(s):
    u='https://www.technodom.kz/pavlodar/p/'+links[s]
    try:
        d=html.fromstring(fetch(u));pp=json.loads(d.xpath('string(//script[@id="__NEXT_DATA__"])'))['props']['pageProps']
        p=pp['initialState']['productInfoStore']['productInfo']
        return dict(sku=s,url=u,product=p['title'],price=p['price'],available=p.get('isAvailable'),stores=pp.get('stockPoints'),fields=[(x.get('title'),x.get('value')) for x in p.get('attributes',[])][:3])
    except Exception as e:return dict(sku=s,error=str(e)[:80])
with concurrent.futures.ThreadPoolExecutor(3) as ex:
    result=list(ex.map(td,links))
(w/'common_td_controls.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf8')
