from pav_collect import *
def call(name,params):
    r=client.post('https://alser.kz/mcp',json={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':name,'arguments':params}},timeout=25)
    r.raise_for_status()
    v=r.json()
    if 'error' in v:raise ValueError(str(v['error'])[:200])
    result=v['result']
    return result.get('structuredContent') or json.loads(result['content'][0]['text'])
if __name__=='__main__':
    calls=[('detail','get_product_detail',dict(keyword='zestkij-disk-ssd-1000gb-kingston-snv3s1000g',location_id='45',city_code='000000009',include_store_availability=True,include_images=False)),('search','search_products',dict(query='910-003357',location_id='45',limit=5)),('shops','get_shops',dict(city_code='000000009'))]
    for k,n,p in calls:
        try:
            v=call(n,p);(w/f'pav2-al-{k}.json').write_text(json.dumps(v,ensure_ascii=False),encoding='utf-8');print(k,str(v)[:600],flush=True)
        except Exception as e:print(k,e,flush=True)
