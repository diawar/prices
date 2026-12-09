from pav4_white import *
import sys
sys.path.insert(0,str(w/'pav4-libs'))
import xlrd
book=xlrd.open_workbook(str(w/'pav-white.xls'),formatting_info=True)
for s in book.sheets():
    print(s.name,s.nrows,s.ncols,len(s.hyperlink_list),flush=True)
    print([s.row_values(i)[:14] for i in range(min(13,s.nrows))],flush=True)
    if s.hyperlink_list:print(s.hyperlink_list[0].url_or_path)
