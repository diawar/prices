import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { FileBlob, SpreadsheetFile } from '@oai/artifact-tool';

const work = path.dirname(fileURLToPath(import.meta.url));
const readJson = async name => JSON.parse(await fs.readFile(path.join(work, name), 'utf8'));
const { rows } = await readJson('bulk_report_data.json');
const matrix = await readJson('multi_market_matches.json');
try {
  const green = await readJson('multi_green_matches.json');
  for (const [id, offer] of Object.entries(green)) matrix[id].GreenPrice = offer;
} catch (error) {
  if (error.code !== 'ENOENT') throw error;
}
const links = await readJson('bulk-links.json');
const input = path.join(work, '..', 'outputs', 'OVER — сравнение цен Алматы.xlsx');
const workbook = await SpreadsheetFile.importXlsx(await FileBlob.load(input));
const sheet = workbook.worksheets.getItem('Сравнение цен');
const categories = new Set(rows.map(row => row.group));
const last = 8 + rows.length + categories.size;
const blocks = [
  { name: 'Directshop', cols: ['Q', 'R', 'S', 'T'] },
  { name: 'Forcecom', cols: ['U', 'V', 'W', 'X'] },
  { name: 'Arondite', cols: ['Y', 'Z', 'AA', 'AB'] },
  { name: 'GreenPrice', cols: ['AC', 'AD', 'AE', 'AF'] },
  { name: 'Другой продавец', cols: ['AG', 'AH', 'AI', 'AJ'] },
];
const money = '#,##0" ₸"';
const signedMoney = '+#,##0" ₸";-#,##0" ₸";0" ₸"';
const signedRate = '+0.0%;-0.0%;0.0%';
const sellerRate = '0.0%;-0.0%;0.0%;""';
const sellerSigned = `${signedRate};""`;
const font = 'Helvetica Neue';
const title = '#233B50';
const fontBase = { name: font, size: 10, color: '#273540' };
const fontLink = { name: font, size: 10, color: '#11538C', underline: 'single' };
const neutralBand = { fill: '#F2F2F2', font: { name: font, size: 10, bold: true, color: title }, horizontalAlignment: 'center', verticalAlignment: 'center', wrapText: true };
const blueBand = { fill: '#E8F0F5', font: { name: font, size: 10, bold: true, color: title }, verticalAlignment: 'center' };
const quoted = val => `"${String(val).replaceAll('"', '""')}"`;
const mainStores = new Set(blocks.slice(0, -1).map(block => block.name));

sheet.getRange(`L5:AJ${last}`).format.font = fontBase;
sheet.getRange(`L5:AJ${last}`).format.verticalAlignment = 'center';
sheet.getRange(`L9:AJ${last}`).format.horizontalAlignment = 'right';
sheet.getRange('B2:AJ2').format.borders = { bottom: { style: 'thin', color: '#B6CCD9' } };
sheet.getRange('B2').values = [['Клубные цены OVER и предложения нескольких продавцов']];
sheet.getRange('F8').values = [['Исходная цена и источник']];
sheet.getRange('E7').values = [['Дороже исходной']];
sheet.getRange('G7').values = [['Дешевле исходной']];
sheet.getRange('B6').values = [['Слева сохранено исходное предложение. Сводка по нескольким магазинам начинается со столбца L.']];
sheet.getRange('L5').values = [['Лучшая из проверенных цен и сравнение по продавцам']];
sheet.getRange('L5').format.font = { name: font, size: 10, bold: true, color: title };
sheet.getRange('L6').values = [['Пустая цена означает, что для этого продавца не подтверждено предложение на одну штуку. Отрицательная разница означает, что OVER дешевле.']];
sheet.getRange('L6:AJ6').format.font = { name: font, size: 10, color: '#526575', italic: true };
sheet.getRange('L8:P8').values = [['Продавцов с ценой', 'Лучшая цена', 'Продавец', 'OVER дороже на', 'OVER дороже, %']];
sheet.getRange('L8:P8').format = neutralBand;
sheet.getRange('B8:AJ8').format.rowHeight = 14;
const width = { L: 17, M: 18, N: 22, O: 18, P: 17 };
for (const [col, size] of Object.entries(width)) sheet.getRange(`${col}5:${col}${last}`).format.columnWidth = size;
for (const block of blocks) {
  const [a, b, c, d] = block.cols;
  sheet.getRange(`${a}7:${d}7`).format = blueBand;
  sheet.getRange(`${a}7`).values = [[block.name]];
  sheet.getRange(`${a}8:${d}8`).values = [['Цена и карточка', 'Наценка от P1', 'OVER дороже на', 'OVER дороже, %']];
  sheet.getRange(`${a}8:${d}8`).format = neutralBand;
  for (const [col, size] of [[a, 29], [b, 16], [c, 18], [d, 17]]) sheet.getRange(`${col}5:${col}${last}`).format.columnWidth = size;
  sheet.getRange(`${b}9:${b}${last}`).setNumberFormat(sellerRate);
  sheet.getRange(`${c}9:${c}${last}`).setNumberFormat(signedMoney);
  sheet.getRange(`${d}9:${d}${last}`).setNumberFormat(sellerSigned);
}
sheet.getRange(`M9:M${last}`).setNumberFormat(money);
sheet.getRange(`O9:O${last}`).setNumberFormat(signedMoney);
sheet.getRange(`P9:P${last}`).setNumberFormat(signedRate);

let n = 8, group = '';
const audit = [];
for (const row of rows) {
  if (group !== row.group) {
    group = row.group;
    n++;
    sheet.getRange(`L${n}:AJ${n}`).format = blueBand;
  }
  n++;
  const offers = matrix[row.id] || {};
  const extra = Object.values(offers).find(offer => !mainStores.has(offer.seller.split(' (')[0]));
  const ordered = blocks.map(block => block.name === 'Другой продавец' ? extra : offers[block.name]);
  const relevant = ordered.filter(Boolean);
  const chosen = relevant.reduce((best, offer) => !best || offer.price < best.price ? offer : best, null);
  const amounts = blocks.map(block => `${block.cols[0]}${n}`);
  const args = amounts.join(',');
  const winner = amounts.reduceRight((rest, cell, i) => `IF(M${n}=${cell},${quoted(ordered[i]?.seller || blocks[i].name)},${rest})`, '""');
  sheet.getRange(`L${n}:P${n}`).formulas = [[
    `=COUNT(${args})`, `=IF(L${n}=0,"",MIN(${args}))`, `=IF(L${n}=0,"",${winner})`,
    `=IF(OR(E${n}="",M${n}=""),"",E${n}-M${n})`, `=IF(O${n}="","",IFERROR(O${n}/M${n},"n.a."))`,
  ]];
  sheet.getRange(`N${n}`).format.horizontalAlignment = 'left';
  for (const [i, block] of blocks.entries()) {
    const offer = ordered[i];
    const [a, b, c, d] = block.cols;
    const price = `${a}${n}`;
    const target = sheet.getRange(price);
    if (offer) {
      target.values = [[offer.price]];
      target.setNumberFormat(`#,##0" ₸ (${offer.seller.replaceAll('"', '')})"`);
      target.format.font = fontLink;
      links[price] = offer.source;
    }
    sheet.getRange(`${b}${n}:${d}${n}`).formulas = [[
      `=IF(OR(C${n}="",${price}=""),"n.a.",IFERROR((${price}-C${n})/C${n},"n.a."))`,
      `=IF(OR(E${n}="",${price}=""),"",E${n}-${price})`,
      `=IF(${c}${n}="","n.a.",IFERROR(${c}${n}/${price},"n.a."))`,
    ]];
  }
  audit.push({ rowNumber: n, id: row.id, p1: Number(row.purchase.purchase_unit_gross), club: row.club, best: chosen, offers: ordered, inactive: Boolean(row.sold_out) });
}

sheet.getRange('L7').values = [['Товаров с 2+ ценами']];
sheet.getRange('M7').formulas = [[`=COUNTIF(L9:L${last},">=2")`]];
sheet.getRange('M7').format.horizontalAlignment = 'center';
sheet.getRange('L7:M7').format.font = { name: font, size: 10, bold: true, color: title };
for (const cols of ['O:P', 'S:T', 'W:X', 'AA:AB', 'AE:AF', 'AI:AJ']) {
  const [a, b] = cols.split(':');
  sheet.getRange(`${a}9:${b}${last}`).conditionalFormats.add('cellIs', { operator: 'lessThan', formula: 0, format: { font: { color: '#24634A' } } });
}
workbook.recalculate();
for (const row of audit) {
  if (sheet.getRange(`M${row.rowNumber}`).values[0][0] !== row.best?.price) throw new Error(`Minimum mismatch in row ${row.rowNumber}`);
}
const example = audit.find(row => row.offers.filter(Boolean).length >= 2);
if (example) {
  const testIndex = example.offers.findIndex(offer => offer && offer.price !== example.best.price);
  const index = testIndex < 0 ? example.offers.findIndex(Boolean) : testIndex;
  const edit = sheet.getRange(`${blocks[index].cols[0]}${example.rowNumber}`);
  const original = example.offers[index].price;
  edit.values = [[example.best.price - 1]];
  workbook.recalculate();
  if (sheet.getRange(`M${example.rowNumber}`).values[0][0] !== example.best.price - 1 ||
      sheet.getRange(`N${example.rowNumber}`).values[0][0] !== example.offers[index].seller) throw new Error('Minimum and winning retailer did not update');
  edit.values = [[original]];
  workbook.recalculate();
}
const errors = await workbook.inspect({ kind: 'match', searchTerm: '#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!', options: { useRegex: true, maxResults: 10 } });
console.log(errors.ndjson);
for (const [name, range] of [['left', 'A1:P16'], ['stores', 'L5:AB17']]) {
  const blob = await workbook.render({ sheetName: sheet.name, range, scale: 1, format: 'png' });
  await fs.writeFile(path.join(work, `multi-${name}.png`), new Uint8Array(await blob.arrayBuffer()));
}
const output = await SpreadsheetFile.exportXlsx(workbook);
await output.save(path.join(work, 'multi-market-raw.xlsx'));
await fs.writeFile(path.join(work, 'multi-market-links.json'), JSON.stringify(links));
await fs.writeFile(path.join(work, 'multi-market-audit.json'), JSON.stringify(audit));
