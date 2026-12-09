import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {Workbook, SpreadsheetFile} from '@oai/artifact-tool';
const dir=path.dirname(fileURLToPath(import.meta.url));
const updated=process.argv.includes('--updated');
const rows=JSON.parse(await fs.readFile(path.join(dir,updated?'common_city_updated.json':'common_city_data.json'),'utf8'));
const count=r=>r.city.filter(x=>x.club&&x.comp).length;
rows.sort((a,b)=>count(b)-count(a)||a.group.localeCompare(b.group,'ru')||a.name.localeCompare(b.name,'ru'));
const wb=Workbook.create(), sh=wb.worksheets.add('Общие товары'), lim=wb.worksheets.add('Причины проигрыша');
const cities=['Алматы','Астана','Павлодар'];
const money='#,##0" ₸"',diff='+#,##0" ₸";-#,##0" ₸";0" ₸"',pct='+0.0%;-0.0%;0.0%';
const linked={name:'Calibri',size:10,color:'#16527D',underline:'single'};
const links=[{},{}],end=8+rows.length;
function write(sheet,ref,value){sheet.getRange(ref).values=[[value]];}
function setup(sheet,last,col,title,description,note,headers,widths){
  sheet.showGridLines=false;
  const area=sheet.getRange('A1:'+col+last);area.format.font={name:'Calibri',size:10,color:'#253B4B'};area.format.verticalAlignment='center';
  for(const [key,width] of Object.entries(widths))sheet.getRange(key+'1:'+key+last).format.columnWidth=width;
  for(const [n,text] of [[2,title],[4,description],[5,note]]){sheet.getRange('B'+n+':'+col+n).merge();write(sheet,'B'+n,text);}
  sheet.getRange('B2:'+col+'2').format={fill:'#234158',font:{name:'Calibri',size:14,bold:true,color:'#FFFFFF'},rowHeight:27,verticalAlignment:'center'};
  sheet.getRange('B8:'+col+'8').values=[headers];
  sheet.getRange('B8:'+col+'8').format={fill:'#DCE9F1',font:{name:'Calibri',bold:true,size:10,color:'#193C54'},verticalAlignment:'center',wrapText:true,rowHeight:32};
  sheet.freezePanes.freezeRows(8);
}
const per=['Клубная OVER',updated?'Минимум в отчёте и продавец':'Минимум и продавец','OVER дороже, ₸','OVER дороже, %'];
setup(sh,end,'S','Одинаковые товары в трёх городах',
  updated?'Клубные цены OVER на 09.12.2026. Предложения конкурентов из отчёта на 08.12, дополнения по Павлодару на 09.12. Полное сравнение в трёх городах: '+rows.filter(r=>count(r)===3).length+' из '+rows.length+' SKU.':'Общие SKU трёх вкладок. Клубные цены OVER проверены 9 декабря 2026 года, цены продавцов взяты из отчёта от 8 декабря.',
  updated?'Цены открывают источники. Для проверки цены OVER выберите город на сайте. Условия заказа и причины пропусков приведены на вкладке «Проверка 101 SKU».':'«н/д» — клубная цена города не подтверждена. «Только под заказ» — местной цены в наличии в отчёте нет. Цена продавца открывает источник.',
  ['Товар OVER','SKU OVER','Артикул','Категория',...per,...per,...per,'Сравнено городов','OVER дороже, городов'],
  {A:2,B:42,C:13,D:24,E:24,F:15,G:31,H:15,I:13,J:15,K:31,L:15,M:13,N:15,O:31,P:15,Q:13,R:13,S:13});
for(const [left,right,name] of [['F','I',cities[0]],['J','M',cities[1]],['N','Q',cities[2]]]){
  const g=sh.getRange(left+'7:'+right+'7');g.merge();g.values=[[name]];g.format={fill:'#43657C',horizontalAlignment:'center',font:{size:11,bold:true,color:'#FFFFFF'},rowHeight:20};
}
const blocks=[['F','G','H','I'],['J','K','L','M'],['N','O','P','Q']];
for(const [idx,r] of rows.entries()){
  const n=9+idx;
  sh.getRange('B'+n+':E'+n).values=[[r.name,r.sku,r.article,r.group]];
  sh.getRange('B'+n).format.font=linked;links[0]['B'+n]=r.url;
  sh.getRange('B'+n+':E'+n).format.wrapText=true;sh.getRange('B'+n).format.rowHeight=42;
  for(const [i,c] of r.city.entries()){
    const [a,b,d,e]=blocks[i];write(sh,a+n,c.club??'н/д');sh.getRange(a+n).setNumberFormat(money);
    if(updated&&c.club){links[0][a+n]=c.clubSource||r.url;sh.getRange(a+n).format.font=linked;}
    write(sh,b+n,c.comp??(updated?'Наличие не подтверждено':c.stockonly?'Только под заказ':'н/д'));
    if(c.comp){sh.getRange(b+n).setNumberFormat('#,##0" ₸ ('+c.seller.replaceAll('"','""')+')"');sh.getRange(b+n).format.font=linked;links[0][b+n]=c.url;}
    sh.getRange(d+n+':'+e+n).formulas=[['=IF(COUNT('+a+n+','+b+n+')=2,'+a+n+'-'+b+n+',"")','=IF(ISNUMBER('+d+n+'),'+d+n+'/'+b+n+',"")']];
    sh.getRange(d+n).setNumberFormat(diff);sh.getRange(e+n).setNumberFormat(pct);
  }
  sh.getRange('R'+n+':S'+n).formulas=[['=COUNT(H'+n+',L'+n+',P'+n+')','=COUNTIF(H'+n+',">0")+COUNTIF(L'+n+',">0")+COUNTIF(P'+n+',">0")']];
}
for(const [,,d,e] of blocks){
  const cf=sh.getRange(d+'9:'+e+end).conditionalFormats;
  cf.add('cellIs',{operator:'lessThan',formula:0,format:{fill:'#93F05A',font:{color:'#00551D',bold:true}}});
  cf.add('cellIs',{operator:'greaterThan',formula:0,format:{fill:'#FF777D',font:{color:'#7D0712',bold:true}}});
}
const losses=rows.filter(r=>r.city.some(c=>c.reason));
setup(lim,8+losses.length,'H','Ограничения по общим товарам',
  'Только общие SKU, для которых OVER дороже хотя бы в одном городе. Причины взяты из расчёта по подтверждённой городской закупочной P1.',
  'Нижняя граница = закупочная города × настроенные коэффициенты. Верхняя = priceLoan × коэффициент потолка.',
  ['Товар OVER','SKU OVER','Артикул','Категория',...cities],{A:2,B:48,C:14,D:23,E:22,F:34,G:34,H:34});
for(const [i,r] of losses.entries()){
  const n=9+i,txt=r.city.map(c=>c.reason??(!c.club?'Клубная цена не подтверждена':!c.comp?'Нет цены в наличии':c.club===c.comp?'Цены равны':'OVER дешевле'));
  lim.getRange('B'+n+':H'+n).values=[[r.name,r.sku,r.article,r.group,...txt]];
  lim.getRange('B'+n+':H'+n).format.wrapText=true;lim.getRange('B'+n).format.rowHeight=42;lim.getRange('B'+n).format.font=linked;links[1]['B'+n]=r.url;
}
if(updated){
  const aud=wb.worksheets.add('Проверка 101 SKU'), detail=rows.filter(r=>r.audit);
  const left=detail.filter(r=>count(r)<3).length;
  links.push({});
  setup(aud,8+detail.length,'L','Проверка 101 SKU по трём городам · 9 декабря 2026',
    'В исходном отчёте у всех 101 SKU отсутствовала хотя бы одна городская клубная цена. У 25 из них также отсутствовала цена конкурента в наличии в Павлодаре.',
    'Полностью дополнено: '+(detail.length-left)+'. Осталось неполных строк: '+left+'. Синие ячейки открывают источник. Перед проверкой клубной цены выберите город в магазине OVER.',
    ['Товар','SKU OVER','Артикул','Клубная OVER','Конкурент в наличии','Клубная OVER','Конкурент в наличии','Клубная OVER','Конкурент в наличии','Сравнено городов','Проверка спорных предложений в Павлодаре'],
    {A:2,B:43,C:14,D:24,E:31,F:35,G:31,H:35,I:31,J:35,K:15,L:43});
  for(const [i,range] of ['E7:F7','G7:H7','I7:J7'].entries()){
    const g=aud.getRange(range);g.merge();g.values=[[cities[i]]];g.format={fill:'#43657C',horizontalAlignment:'center',font:{bold:true,color:'#FFFFFF'}};
    const data=detail.map(r=>r.city[i]);
    const coverage=(field,old)=>[data.filter(c=>!c[old]).length,data.filter(c=>!c[old]&&c[field]).length,data.filter(c=>!c[field]).length].join(' / ');
    const band=aud.getRange(range.replaceAll('7','6'));band.merge();
    band.values=[['Не хватало / добавлено / осталось\nOVER '+coverage('club','oldClub')+'     Конкуренты '+coverage('comp','oldComp')]];
    band.format={fill:'#EDF4F7',font:{size:10,color:'#294759'},horizontalAlignment:'center',verticalAlignment:'center',rowHeight:32,wrapText:true};
  }
  for(const [ix,r] of detail.entries()){
    const n=9+ix;aud.getRange('B'+n+':D'+n).values=[[r.name,r.sku,r.article]];
    aud.getRange('B'+n+':L'+n).format.wrapText=true;aud.getRange('B'+n).format.rowHeight=66;
    aud.getRange('B'+n).format.font=linked;links[2]['B'+n]=r.url;
    for(const [i,c] of r.city.entries()){
      const [a,b]=[['E','F'],['G','H'],['I','J']][i];const price=v=>Number(v).toLocaleString('ru-RU')+' ₸';
      const cl=c.oldClub?'Была в отчёте · '+price(c.club):c.club?'Добавлена 09.12 · '+price(c.club):'Не подтверждена · карточка OVER вернула HTTP 503';
      const cp=c.oldComp?'Была в отчёте · '+price(c.comp)+' · '+c.seller:c.comp?'Добавлена 09.12 · '+price(c.comp)+' · '+c.seller+'\n'+c.condition:'Наличие не подтверждено. '+(c.oldOrder||'Предложения в отчёте только под заказ.');
      for(const [k,label,old,found,url] of [[a,cl,c.oldClub,c.club,c.clubSource||r.url],[b,cp,c.oldComp,c.comp,c.url||c.attemptLink]]){
        write(aud,k+n,label);const cell=aud.getRange(k+n);
        if(!old)cell.format.fill=found?'#C4E5F7':'#FFF0C9';
        if(url){links[2][k+n]=url;cell.format.font=linked;}
      }
    }
    write(aud,'K'+n,count(r));
    if(r.city[2].checkNote){write(aud,'L'+n,r.city[2].checkNote);links[2]['L'+n]=r.city[2].checkURL;aud.getRange('L'+n).format.font=linked;}
  }
}
wb.recalculate();
if(updated){
  const preview=await wb.render({sheetName:'Проверка 101 SKU',range:'A6:J12',scale:0.8,format:'png'});
  await fs.writeFile(path.join(dir,'common_audit_preview.png'),new Uint8Array(await preview.arrayBuffer()));
}
const xlsx=await SpreadsheetFile.exportXlsx(wb);await xlsx.save(path.join(dir,'common_city_base.xlsx'));
await fs.writeFile(path.join(dir,'common_city_links.json'),JSON.stringify(links));
