from pav4_white import w,missing,full,matches,json
offers=[]
for o in json.loads((w/'pav4-white-details.json').read_text(encoding='utf8')):
    i=o['i'];r=missing[i];art=r['article']
    if i<26:
        if not(matches(i,r,o['title']) and full(art,o['attrs']['Модель'])):continue
        if i==22 and o['attrs']['UID товара']!='100-000000651':continue
    elif not(i==79 and o['attrs'].get('Модель')==art):continue
    assert o['addresses'] and o['price']>0
    offers.append(o)
for o in json.loads((w/'pav4-kas-details.json').read_text(encoding='utf8')):
    if o['ident'] and o['i']==182 and o['points']:offers.append(o)
assert len(offers)==len({(o['i'],o['seller']) for o in offers})
(w/'pav4-final.json').write_text(json.dumps(offers,ensure_ascii=False),encoding='utf8')
print('confirmed',len(offers))
