from dec9_threshold_p1 import query,w,json
skus=[r['sku'] for r in json.loads((w/'common_city_data.json').read_text(encoding='utf8'))]
if __name__=='__main__':
    result={}
    for i in range(0,len(skus),40):
        for x in query(skus[i:i+40]):
            result[str(x['skuOver'])]=dict(upper=x.get('priceLoan'),cities=x.get('overCityPrices'))
    (w/'common_p1_cost.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf8')
