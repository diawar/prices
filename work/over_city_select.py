import re,json,urllib.request as req,urllib.parse as up
from http.cookiejar import CookieJar
from pathlib import Path
from lxml import html
w=Path(__file__).parent
base='https://over-shop.kz'
path='/catalog/komplektuyushchie_pk/materinskie_platy/33337/'
op=req.build_opener(req.HTTPCookieProcessor(CookieJar()))
op.addheaders=[('User-Agent','Mozilla/5.0')]
def read(u,post=None):
    with op.open(req.Request(u,data=post,headers={'X-Requested-With':'XMLHttpRequest','Referer':base+path}),timeout=25) as r:return r.read().decode('utf8','replace')
if __name__=='__main__':
    form=read(base+'/ajax/form.php?'+up.urlencode(dict(form_id='city_chooser',url=path)))
    sid=re.search(r'"bitrix_sessid":"(\w+)"',form)[1];out={}
    for name in ['Астана','Павлодар','Алматы']:
        args=dict(mode='ajax',c='aspro:regionality.list.max',action='searchCities',sessid=sid,SITE_ID='s1',siteId='s1',url=path,term=name,lang='ru')
        result=json.loads(read(base+'/bitrix/services/main/ajax.php?'+up.urlencode(args),b''))
        rows=(result.get('data') or {}).get('cities',[])
        print(name,[(r.get('NAME'),r.get('ID'),r.get('LOCATION_ID'),r.get('URL')) for r in rows][:4],result.get('status'),flush=True)
        for r in rows:
            if r['NAME']==name:out[name]={k:r.get(k) for k in ('ID','LOCATION_ID','URL')}
    (w/'over-city-select.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
