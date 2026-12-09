from pav3_probe import *
from urllib.parse import urljoin
from http.cookiejar import CookieJar
from functools import partial
from collections import Counter
base='https://shop.kz'
missing={int(i):r for i,r in json.loads((w/'pav4-missing.json').read_text(encoding='utf8')).items()}
catalog=set(u for u in re.findall(r'<loc>(.*?)</loc>',(w/'pav-more-wmap').read_text(encoding='utf-8-sig')) if '/pavlodar/offers/' in u and len(u.split('/'))==7)
slugs='protsessory videokarty operativnaya-pamyat materinskie-platy bloki-pitaniya korpusa kulery-dlya-protsessora termopasta ssd-diski monitory myshi klaviatury naushniki-i-garnitury veb-kamery akusticheskie-sistemy-i-kolonki noutbuki ultrabuki igrovye-noutbuki apple-macbook kholodilniki pylesosy blendery-sokovyzhimalki feny-elektroshchiptsy uvlazhniteli-i-ochistiteli-vozdukha uborka-doma proektory marshrutizatory routery-modemy setevye-karty-adaptery kommutatory-switch tochki-dostupa'.split()
op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
def get(u,ajax=False):
    headers={'User-Agent':'Mozilla/5.0'}
    if ajax:headers['X-Requested-With']='XMLHttpRequest'
    with op.open(urllib.request.Request(u,headers=headers),timeout=38) as r:return r.read()
def xclass(c):return 'contains(concat(" ",normalize-space(@class)," ")," '+c+' ")'
def txt(e):return ' '.join(e.text_content().split())
def read_doc(u):return html.fromstring(get(u).decode('utf8','replace'))
def page(url):
    d=read_doc(url);assert d.xpath('//input[@name="instock" and @checked]'),url
    rec={}
    for el in d.xpath('//*['+xclass('bx_catalog_item')+']'):
        a=el.xpath('.//*['+xclass('bx_catalog_item_title')+']//a[@href]')
        vals=[t.strip() for t in el.xpath('.//text()') if t.strip()]
        if not a or 'Цена в интернет-магазине' not in vals:continue
        amt=re.sub(r'\D','',vals[vals.index('Цена в интернет-магазине')+1])
        if amt:rec[urljoin(base,a[0].get('href'))]=(txt(a[0]),int(amt),url)
    links=d.xpath('//a[contains(@href,"PAGEN_2=")]/@href')
    maxpage=max([1]+[int(m[1]) for u in links if (m:=re.search(r'PAGEN_2=(\d+)',u))])
    return rec,maxpage
def norm(s):return ' '.join(re.findall(r'[a-zа-я0-9]+',s.lower()))
def full(t,k):return ' '+norm(k)+' ' in ' '+norm(t)+' '
def matches(i,r,t):
    art=r['article']
    if i<26:
        c=art.replace(' OEM','').replace(' ОЕМ','')
        return full(t,c) and 'oem' in t.lower() and 'кулер' not in t.lower()
    if full(t,art):return True
    ts=set(norm(t).split());rt=set(norm(r['title']).split())
    brand=r.get('brand','')
    return bool(brand and full(t,brand) and any(k in ts for k in rt if re.search('[0-9]',k) and re.search('[a-z]',k) and len(k)>=4 and not re.fullmatch(r'\d+(gb|tb|hz|khz|mhz|w|g)',k) and not re.fullmatch(r'(ddr|gddr)\d+',k)))
def group(url):
    cache=w/('pav4-cat-'+url.rstrip('/').split('/')[-1]+'.json')
    if cache.exists():return json.loads(cache.read_text(encoding='utf8'))
    records={};pg=1;target=1
    while pg<=target and pg<=120:
        u=url if pg==1 else url+'?PAGEN_2='+str(pg)
        for attempt in range(2):
            try:
                rec,np=page(u);break
            except Exception as e:
                if attempt: print('error',u,str(e)[:80],flush=True);return records
        records.update(rec);target=max(np,target);pg+=1
    if records:cache.write_text(json.dumps(records,ensure_ascii=False),encoding='utf8')
    return records
def main():
    u=base+'/pavlodar/offers/protsessory/'
    get(u);print(get(u+'?ajax=y&instock=on',True)[:120],flush=True)
    cats=[u for u in catalog if u.split('/')[-2] in slugs]+[u+'amd/',u+'intel/']
    allr={}
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        for u,res in zip(sorted(cats),pool.map(group,sorted(cats))):allr.update(res);print(u.split('/')[-2],len(res),flush=True)
    out={i:[(url,*o) for url,o in allr.items() if matches(i,r,o[0])] for i,r in missing.items()}
    (w/'pav4-white-candidates.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
    print('totals',len(allr),sum(map(len,out.values())),sum(bool(v) for v in out.values()),flush=True)
if __name__=='__main__':main()
