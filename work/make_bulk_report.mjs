import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { SpreadsheetFile, Workbook } from '@oai/artifact-tool';

const work = path.dirname(fileURLToPath(import.meta.url));
const { rows, totals } = JSON.parse(await fs.readFile(path.join(work, 'bulk_report_data.json'), 'utf8'));
const workbook = Workbook.create();
const sheet = workbook.worksheets.add('Сравнение цен');
const sheets = { main: sheet.name };
const fmtMoney = '#,##0" ₸"';
const fmtPercent = '0.0%';
const fmtGap = '+#,##0" ₸";-#,##0" ₸";0" ₸"';
const fmtRateGap = '+0.0%;-0.0%;0.0%';
const headers = ['Модель и артикул', 'Закупочная P1', 'Наценка OVER', 'Клубная OVER', 'Цена конкурента и источник', 'Наценка от нашей P1', 'OVER дороже на', 'OVER дороже, %'];
const font = 'Helvetica Neue';
const linkStyle = { name: font, size: 10, color: '#11538C', underline: 'single' };
const entries = [], hyperlinks = {};
let group = '';
for (const item of rows) {
  if (item.group !== group) {
    group = item.group;
    entries.push({ group });
  }
  entries.push({ item });
}
const start = 9;
const last = start + entries.length - 1;
const content = sheet.getRange(`A2:K${last}`);
content.format.font = { name: font, size: 10, color: '#273540' };
content.format.verticalAlignment = 'center';
sheet.showGridLines = false;
const widths = { A: 2.83203125, B: 62, C: 18, D: 17, E: 18, F: 32, G: 21, H: 18, I: 18, J: 3, K: 32 };
for (const [letter, width] of Object.entries(widths)) sheet.getRange(`${letter}2:${letter}${last}`).format.columnWidth = width;
sheet.getRange('B2').values = [['Клубные цены OVER и цены конкурентов']];
sheet.getRange('B2').format.font = { name: font, size: 14, bold: true, color: '#233B50' };
sheet.getRange('B2:I2').format.borders = { bottom: { style: 'thin', color: '#B6CCD9' } };
sheet.getRange('B2:I2').format.rowHeight = 23;
sheet.getRange('B3').values = [[sheets.main]];
sheet.getRange('B5').values = [['Алматы, 8 декабря 2026 года. Цены за одну штуку с НДС, без доставки.']];
sheet.getRange('B6').values = [['Наценка от нашей P1 рассчитана по цене конкурента. Отрицательная разница означает, что OVER дешевле.']];
sheet.getRange('B5:I6').format.font = { name: font, size: 10, italic: true, color: '#526575' };
sheet.getRange('C7:I7').values = [['Товаров', null, 'OVER дороже', null, 'OVER дешевле', null, null]];
sheet.getRange('D7').formulas = [[`=COUNT(C${start}:C${last})`]];
sheet.getRange('F7').formulas = [[`=COUNTIFS(H${start}:H${last},">0",K${start}:K${last},"<>Витрина OVER: нет в наличии")`]];
sheet.getRange('H7').formulas = [[`=COUNTIFS(H${start}:H${last},"<0",K${start}:K${last},"<>Витрина OVER: нет в наличии")`]];
sheet.getRange('C7:H7').format.font = { name: font, size: 10, bold: true, color: '#233B50' };
for (const cell of ['D7', 'F7', 'H7']) sheet.getRange(cell).format.horizontalAlignment = 'center';
sheet.getRange('B8:I8').values = [headers];
sheet.getRange('K8').values = [['Условия и наличие']];
sheet.getRange('B8:I8').format = { fill: '#F2F2F2', font: { name: font, size: 10, bold: true, color: '#233B50' }, horizontalAlignment: 'center', verticalAlignment: 'center', rowHeight: 14 };
sheet.getRange('K8').format.font = { name: font, size: 10, bold: true, color: '#233B50' };
sheet.getRange(`B${start}:I${last}`).format.rowHeight = 14;
sheet.getRange(`C${start}:I${last}`).format.horizontalAlignment = 'right';
sheet.getRange(`B${start}:I${last}`).values = entries.map(({ group, item }) => {
  if (group) return [group, null, null, null, null, null, null, null];
  const article = item.article;
  const label = item.title.toLocaleLowerCase().includes(article.toLocaleLowerCase()) ? item.title : `${item.title} (${article})`;
  return [label, Number(item.purchase.purchase_unit_gross), null, item.club, item.price, null, null, null];
});
sheet.getRange(`C${start}:C${last}`).setNumberFormat(fmtMoney);
sheet.getRange(`D${start}:D${last}`).setNumberFormat(fmtPercent);
sheet.getRange(`E${start}:E${last}`).setNumberFormat(fmtMoney);
sheet.getRange(`G${start}:G${last}`).setNumberFormat(fmtPercent);
sheet.getRange(`H${start}:H${last}`).setNumberFormat(fmtGap);
sheet.getRange(`I${start}:I${last}`).setNumberFormat(fmtRateGap);
for (const [index, { group, item }] of entries.entries()) {
  const n = start + index;
  if (group) {
    sheet.getRange(`A${n}`).values = [['x']];
    sheet.getRange(`A${n}`).format.font = { name: font, size: 10, color: '#ACBCC8' };
    sheet.getRange(`B${n}:I${n}`).format.fill = '#E8F0F5';
    sheet.getRange(`B${n}:I${n}`).format.font = { name: font, size: 10, bold: true, color: '#233B50' };
    continue;
  }
  const labelCell = sheet.getRange(`B${n}`);
  labelCell.format.font = linkStyle;
  labelCell.format.wrapText = true;
  if (String(labelCell.values[0][0]).length > 75) labelCell.format.autofitRows();
  const seller = sheet.getRange(`F${n}`);
  seller.format.font = linkStyle;
  seller.setNumberFormat(`#,##0" ₸ (${item.seller.replaceAll('"', '')})"`);
  hyperlinks[`B${n}`] = item.url;
  hyperlinks[`F${n}`] = item.source;
  if (item.note) sheet.getRange(`K${n}`).values = [[item.note]];
  sheet.getRange(`D${n}`).formulas = [[`=IF(OR(C${n}="",E${n}=""),"n.a.",IFERROR((E${n}-C${n})/C${n},"n.a."))`]];
  sheet.getRange(`G${n}:I${n}`).formulas = [[
    `=IF(OR(C${n}="",F${n}=""),"n.a.",IFERROR((F${n}-C${n})/C${n},"n.a."))`,
    `=IF(OR(E${n}="",F${n}=""),"",E${n}-F${n})`,
    `=IF(H${n}="","n.a.",IFERROR(H${n}/F${n},"n.a."))`,
  ]];
}
sheet.getRange(`H${start}:I${last}`).conditionalFormats.add('cellIs', { operator: 'lessThan', formula: 0, format: { font: { color: '#24634A' } } });
sheet.freezePanes.freezeRows(8);
workbook.recalculate();
const example = entries.findIndex(entry => entry.item && !entry.item.sold_out) + start;
const firstItem = entries[example - start].item;
const value = sheet.getRange(`H${example}`);
if (value.values[0][0] !== firstItem.club - firstItem.price) throw new Error('Difference did not reconcile');
const amt = sheet.getRange(`F${example}`);
amt.values = [[firstItem.price + 100]];
workbook.recalculate();
if (value.values[0][0] !== firstItem.club - firstItem.price - 100) throw new Error('Price update did not recalculate');
amt.values = [[null]];
workbook.recalculate();
if (sheet.getRange(`G${example}`).values[0][0] !== 'n.a.' || value.values[0][0] !== '') throw new Error('Missing price did not clear the comparison');
amt.values = [[0]];
workbook.recalculate();
if (sheet.getRange(`I${example}`).values[0][0] !== 'n.a.') throw new Error('Zero benchmark must not show a percentage');
amt.values = [[firstItem.price]];
workbook.recalculate();
if (Number(sheet.getRange('D7').values[0][0]) !== totals.total || Number(sheet.getRange('F7').values[0][0]) !== totals.high || Number(sheet.getRange('H7').values[0][0]) !== totals.low) throw new Error('Summary did not reconcile');
const results = await workbook.inspect({ kind: 'match', searchTerm: '#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!', options: { useRegex: true, maxResults: 10 } });
console.log(results.ndjson);
const preview = await workbook.render({ sheetName: sheet.name, range: 'A1:I18', scale: 1.0, format: 'png' });
await fs.writeFile(path.join(work, 'bulk-preview.png'), new Uint8Array(await preview.arrayBuffer()));
await fs.writeFile(path.join(work, 'bulk-links.json'), JSON.stringify(hyperlinks));
const file = await SpreadsheetFile.exportXlsx(workbook);
await file.save(path.join(work, 'bulk-raw.xlsx'));
console.log(JSON.stringify({ ...totals, verifiedCells: [example, last] }));
