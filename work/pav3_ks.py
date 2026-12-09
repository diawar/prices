from pav3_kas import *
def lookup(q):
    u='https://kaspi.kz/yml/product-view/pl/results?'+urlencode({'text':q,'q':'','c':city,'page':0})
    return json.loads(fetch(u,headers={'Referer':'https://kaspi.kz/shop/search/?'+urlencode({'text':q,'c':city})}))
if __name__=='__main__':
    for q in ['910-003357','NT01N930E-512G-E4X','MFYN4HX/A','TL-WN725N']:
        try:
            r=lookup(q);(w/('pav3-search-'+q.replace('/','')+'.json')).write_text(json.dumps(r,ensure_ascii=False),encoding='utf8')
            print(q,list(r),str(r)[:650],flush=True)
        except Exception as e:print(q,e,flush=True)
