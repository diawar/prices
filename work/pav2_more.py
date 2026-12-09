from pav2_probe import *
from urllib.parse import urlencode
links={'alsmap':'https://alser.kz/sitemap.xml','alrobots':'https://alser.kz/robots.txt','fsthome':'https://shop.fst.kz/','ecom':'https://www.ecom.kz','loc':'https://alser.kz/pavlodar/p/zestkij-disk-ssd-1000gb-kingston-snv3s1000g','kas':'https://kaspi.kz/shop/p/kingston-snv3s-1000g-1000-gb-123793481/?c=551010000'}
with ThreadPoolExecutor(5) as pool:list(pool.map(probe,links.items()))
