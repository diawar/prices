from pav2_probe import *
u='https://alser.kz/p/zestkij-disk-ssd-1000gb-kingston-snv3s1000g'
links={'ad':u,'adc':u+'?city=pavlodar','ajs':'https://alser.kz/_nuxt/DsR96p2D.js','asite':'https://alser.kz/shops','fstmap':'https://shop.fst.kz/sitemap.xml','mechapi':'https://www.mechta.kz/api/v2/catalog/search?q=910-003357&city_id=9'}
with ThreadPoolExecutor(5) as pool:list(pool.map(probe,links.items()))
