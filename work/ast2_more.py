from ast2_probe import *
urls={'lin':'https://www.liner.kz/catalog/komplektuyushchie/protsessory/58494/','linsearch':'https://www.liner.kz/search/?q=12400F','rash':'https://rashodnik.kz/catalog/komplektuyushchie/protsessory/protsessor_cpu_intel_core_i5_12400f_lga1700_oem/','rashmap':'https://rashodnik.kz/sitemap.xml','timsearch':'https://timing.kz/catalog/?q=12400F','ecodel':'https://eco-energy.kz/delivery_info','timdel':'https://timing.kz/help/delivery/','volca':'https://volca.kz/'}
with concurrent.futures.ThreadPoolExecutor(6) as pool:list(pool.map(probe,urls.items()))
