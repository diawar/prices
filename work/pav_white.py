from pav_collect import *
cats={
'Процессоры':'protsessory','Видеокарты':'videokarty','Оперативная память':'operativnaya-pamyat','Материнские платы':'materinskie-platy','Блоки питания':'bloki-pitaniya','Корпуса':'korpusa','Охлаждение':'kulery-dlya-protsessora vodyanoe-okhlazhdenie','NVMe SSD':'ssd-diski','Внешние накопители':'usb-vneshnie-zhestkie-diski','Мониторы':'monitory','Мыши':'myshi','Клавиатуры':'klaviatury','Комплекты клавиатура + мышь':'klaviatury','Гарнитуры и наушники':'naushniki-i-garnitury','Веб-камеры':'veb-kamery','Акустика':'akusticheskie-sistemy-i-kolonki','Ноутбуки':'noutbuki ultrabuki','Бытовая техника':'kholodilniki pylesosy blendery-sokovyzhimalki ukhоd-za-polostyu-rta feny-elektroshchiptsy','Мобильные устройства':'smartfony smart-chasy','Сетевое оборудование':'marshrutizatory adaptery-wi-fi kommutatory'}
category_urls={u.split('/')[-2]:u for u in re.findall(r'<loc>(.*?)</loc>',(w/'pav-more-wmap').read_text(encoding='utf-8-sig')) if '/pavlodar/offers/' in u and len(u.split('/'))==7}
home=category_urls['myshi'];get(home)
response=client.get(home,params={'ajax':'y','instock':'on'},headers={'X-Requested-With':'XMLHttpRequest'})
assert 'true' in response.text and BeautifulSoup(get(home).content,'lxml').select_one('input[name=instock][checked]')
def items(url):
    r=get(url)
    if not r:return {},0
    d=BeautifulSoup(r.content,'lxml')
    if not d.select_one('input[name=instock][checked]'):return {},0
    records={}
    for elem in d.select('.bx_catalog_item'):
        a=elem.select_one('.bx_catalog_item_title a[href]')
        if not a:continue
        lines=[' '.join(t.split()) for t in elem.stripped_strings]
        try:
            ix=lines.index('Цена в интернет-магазине')
            pr=int(re.sub(r'\D','',lines[ix+1]))
        except (ValueError,IndexError):continue
        records[urljoin(url,a['href'])]=(a.get_text(' ',strip=True),pr,url)
    pages=[int(n) for n in re.findall('PAGEN_2=(\\d+)',str(d.select_one('.bx-pagination') or d.select('a[href*=PAGEN]')))]
    return records,max(pages or [1])
def main():
    slugs=set(x for keys in cats.values() for x in keys.split() if x in category_urls)
    got={}
    tasks=[]
    with ThreadPoolExecutor(6) as pool:
        for slug,(rec,np) in zip(sorted(slugs),pool.map(items,[category_urls[s] for s in sorted(slugs)])):
            got[slug]=rec
            tasks.extend((slug,category_urls[slug]+'?PAGEN_2='+str(n)) for n in range(2,min(np,28)+1))
        for (slug,_),(rec,_) in zip(tasks,pool.map(items,[url for _,url in tasks])):got[slug].update(rec)
    cand=defaultdict(list)
    for i,row in enumerate(rows):
        for slug in cats.get(row['group'],'').split():
            for url,(title,price,source) in got.get(slug,{}).items():
                key=compact(row['article']);hs=models(row);val=compact(title)
                if key in val or (hs & tokens(title) and compact(row.get('brand') or '') in val):
                    cand[url].append((i,price,source))
    print('filtered cards',sum(map(len,got.values())),'candidate',len(cand),flush=True)
    def check(pair):
        url,entries=pair;r=get(url)
        if not r:return []
        d=BeautifulSoup(r.content,'lxml');t=[' '.join(v.split()) for v in d.stripped_strings]
        if not d.h1:return []
        title=d.h1.get_text(' ',strip=True)
        try: price=int(re.sub(r'\D','',t[t.index('Цена в интернет-магазине')+1]))
        except (ValueError,IndexError):return []
        values=[t[n+1] for n,x in enumerate(t[:-1]) if x in ('UID товара','Модель','Партномер','Код производителя')]
        out=[]
        for i,cp,source in entries:
            art=rows[i]['article']
            if price!=cp or price<=0:continue
            if any(art.casefold()==v.casefold() for v in values) or re.search(r'(?<![a-z0-9-])'+re.escape(art)+r'(?![a-z0-9/-])',title,re.I):
                out.append(dict(i=i,seller='Белый Ветер',price=price,condition='В наличии · каталог Павлодара',title=title,source=url,stock_url=source))
        return out
    with ThreadPoolExecutor(6) as pool:out=[o for rr in pool.map(check,cand.items()) for o in rr]
    (w/'pav-white-confirmed.json').write_text(json.dumps(out,ensure_ascii=False),encoding='utf-8')
    print(len(out),flush=True)
if __name__=='__main__':main()
