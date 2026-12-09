from pav_probe import probe
from concurrent.futures import ThreadPoolExecutor
urls={'ts':'https://www.technodom.kz/pavlodar/search?query=SNV3S%2F1000G','ss':'https://www.sulpak.kz/Search/Index?searchText=SNV3S%2F1000G','scard':'https://www.sulpak.kz/g/vnutrennie-nakopiteli-ssd-kingston-snv3s1000g/pavlodar','wsearch':'https://shop.kz/pavlodar/search/?q=SNV3S%2F1000G','xs':'https://www.sulpak.kz/Search/Index?searchText=910-003357','tapi':'https://api.technodom.kz/katalog/api/v1/products/search?query=910-003357&city_id=551010000&limit=6'}
with ThreadPoolExecutor(5) as pool:list(pool.map(probe,urls.items()))
