from ast3_search import *
from urllib.parse import urlsplit
def lines(file):return [json.loads(l) for l in file.read_text(encoding='utf8').splitlines()]
names=read('extended-almaty-data')['rows']
mapped={x['sku']:x['group'] for x in names}
sections={tuple(x['url'].split('/')[4:6]):x['group'] for x in names if x['group'] not in ('NVMe SSD','Ноутбуки')}
over={v['sku']:v for v in lines(w/'ast3-overprices.jsonl') if v.get('club')}
def group(s,r):
    route=r['url'].split('/')[4:-2]
    if s in mapped:return mapped[s]
    if 'ssd_m_2_nvme' in route:return 'NVMe SSD'
    if tuple(route[:2]) in sections:return sections[tuple(route[:2])]
    if route[:2]==['noutbuki_i_kompyutery','noutbuki']:return 'Ноутбуки'
    return {'setevoe_oborudovanie':'Сетевое оборудование','bytovaya_tekhnika':'Бытовая техника','mobilnye_ustroystva':'Мобильные устройства'}.get(route[0],r['category'])
def colors(t):
    terms={'black':'black|ч[её]рн[а-я]*','white':'white|белый|белая|белые','blue':'blue|синий|синяя|синие','pink':'pink|розов[а-я]+','red':'red|красн[а-я]+','purple':'purple|фиолетов[а-я]+','green':'green|зел[её]н[а-я]+','silver':'silver|серебрист[а-я]+','gray':'grey|gray|серый|серая|серые|graphite','yellow':'yellow|ж[её]лт[а-я]+'}
    return {a for a,rx in terms.items() if re.search(r'\b(?:'+rx+r')\b',t,re.I)}
exclusions={'88913639','88911488','88951988','88931447','88908426','88900415'}
def eligible(o):
    s=o['sku'];r=items[s];name=r['name'];title=o['title'];a=r['article'];wordsrc=key(title)
    if s in exclusions:return False
    if o.get('seller')=='Technodom' and not brand(r,re.split(r'\bдля\b',title,flags=re.I)[0]):return False
    if re.search(r'[a-z0-9]-'+re.escape(a)+r'(?![a-z0-9])',title,re.I) and not re.search(r'(?<![a-z0-9-])'+re.escape(a)+r'(?![a-z0-9-])',title,re.I):return False
    if re.search(r'подарок',title,re.I):return False
    if colors(name) and colors(title) and not colors(name)&colors(title):return False
    # A marketplace model can contain the complete shorter part number for a different variant.
    for other in candidates(title):
        if other!=s and items[other]['brand']==r['brand'] and key(a) in key(items[other]['article']) and len(key(a))<len(key(items[other]['article'])) and exact(items[other],title):
            return False
    for match in re.finditer(re.escape(a)+r'\s+(plus|pro|max|mini|nano|lite|v\d+(?:\.\d+)?|(?:wi-?fi)\d*)\b',title,re.I):
        if not re.search(r'\b'+re.escape(match[1])+r'\b',name,re.I):return False
    def pattern(t,rx):return set(re.findall(rx,t.lower()))
    for rx in (r'\bddr[345]\b',r'(?<![a-zа-я0-9])(?:oem|box)\b'):
        x,y=pattern(name,rx),pattern(title,rx)
        if x and y and not x&y:return False
    return True
groups=defaultdict(dict);skips=Counter()
for m in ('lin','white-city','rash','seg','td','kas'):
    for v in lines(w/('ast3-'+m+'.jsonl')):
        if not (o:=v.get('offer')):continue
        if not eligible(o):skips['variant']+=1;continue
        s=o['sku'];seller=o['seller']
        if seller not in groups[s] or groups[s][seller]['price']>o['price']:groups[s][seller]=o
out={}
for s,offers in groups.items():
    r=items[s];p=over.get(s,{})
    club=p.get('club') or float(r['bonus'] or 0)
    if club<=0:continue
    out[s]=dict(sku=s,group=group(s,r),article=r['article'],url=r['url'],title=p.get('title') or r['name'],club=club,p1=float(r['p1']) if r['p1'] else None,price_source=p.get('price_source') or (r['url'] if p else 'P1 · priceBonus'),offers=list(offers.values()))
(w/'ast3-reviewed.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
print('SKU',len(out),'offers',sum(len(v['offers']) for v in out.values()),'excluded',skips,'by seller',Counter(o['seller'] for v in out.values() for o in v['offers']))
