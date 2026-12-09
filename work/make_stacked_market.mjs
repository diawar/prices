import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { SpreadsheetFile, Workbook } from '@oai/artifact-tool';

const work = path.dirname(fileURLToPath(import.meta.url));
const read = async name => JSON.parse(await fs.readFile(path.join(work, name), 'utf8'));
const extended = process.argv.includes('--extended');
const master = await read(extended ? 'extended-almaty-data.json' : 'bulk_report_data.json');
const { rows } = master;
const source = extended ? master.audit : await read('multi-market-audit.json');
const catalog = new Map(source.map(row => [row.id, row]));
const book = Workbook.create();
const sheet = book.worksheets.add('Алматы');
const font = 'Helvetica Neue';
const normal = { name: font, size: 10, color: '#273540' };
const sourceFont = { name: font, size: 10, color: '#11538C', underline: 'single' };
const title = '#233B50';
const money = '#,##0" ₸"';
const deltaMoney = '+#,##0" ₸";-#,##0" ₸";0" ₸"';
const deltaPercent = '+0.0%;-0.0%;0.0%';
const links = {}, audit = [], categories = [], table = [];
const first = 9;
let group = null;

for (const product of rows) {
  const snapshot = catalog.get(product.id);
  if (!snapshot || snapshot.p1 !== Number(product.purchase.purchase_unit_gross) || snapshot.club !== product.club) throw new Error(`Product snapshot mismatch: ${product.id}`);
  const offers = snapshot.offers.filter(Boolean).sort((a, b) => a.price - b.price || a.seller.localeCompare(b.seller));
  if (!offers.length) throw new Error(`No preserved offers: ${product.id}`);
  if (group !== product.group) {
    categories.push(first + table.length);
    group = product.group;
    table.push([group, null, null, null, null, null, null, null]);
  }
  const line = first + table.length;
  const name = product.title.toLowerCase().includes(product.article.toLowerCase()) ? product.title : `${product.title} (${product.article})`;
  const available = product.sold_out ? `${name} — нет в наличии у OVER` : name;
  table.push([available, snapshot.p1, null, snapshot.club, null, null, null, null]);
  links[`B${line}`] = product.over_source || product.url;
  const offersWithRows = offers.map(offer => {
    const rr = first + table.length;
    table.push([null, null, null, null, offer.price, null, null, null]);
    links[`F${rr}`] = offer.source;
    return { ...offer, row: rr };
  });
  audit.push({ id: product.id, line, p1: snapshot.p1, club: snapshot.club, offers: offersWithRows });
}
const last = first + table.length - 1;
const workRange = sheet.getRange(`A2:I${last}`);
workRange.format.font = normal;
workRange.format.verticalAlignment = 'center';
sheet.showGridLines = false;
const widths = { A: 2.83203125, B: 63, C: 15, D: 14, E: 15, F: 28, G: 20, H: 16, I: 16 };
for (const [col, width] of Object.entries(widths)) sheet.getRange(`${col}2:${col}${last}`).format.columnWidth = width;
sheet.getRange('B2').values = [['Цены конкурентов по каждому товару OVER']];
sheet.getRange('B2').format.font = { name: font, size: 14, bold: true, color: title };
sheet.getRange('B2:I2').format.borders = { bottom: { style: 'thin', color: '#B6CCD9' } };
sheet.getRange('B2:I2').format.rowHeight = 23;
sheet.getRange('B3').values = [[sheet.name]];
sheet.getRange('B5').values = [['Алматы, 8 декабря 2026 года. Цены за одну штуку с НДС, без доставки.']];
sheet.getRange('B6').values = [['Предложения идут под товаром. Отрицательная разница означает, что OVER дешевле.']];
sheet.getRange('B5:I6').format.font = { name: font, size: 10, italic: true, color: '#526575' };
sheet.getRange('B7').values = [[`${rows.length} товаров, ${audit.reduce((sum, x) => sum + x.offers.length, 0)} предложений, ${audit.filter(x => x.offers.length >= 2).length} товаров с ценами нескольких продавцов`]];
sheet.getRange('B7').format.font = { name: font, size: 10, bold: true, color: title };
sheet.getRange('B8:I8').values = [['Модель и артикул', 'Закупочная P1', 'Наценка OVER', 'Клубная OVER', 'Цена и продавец', 'Наценка от нашей P1', 'OVER дороже на', 'OVER дороже, %']];
sheet.getRange('B8:I8').format = { fill: '#F2F2F2', font: { name: font, size: 10, bold: true, color: title }, horizontalAlignment: 'center', verticalAlignment: 'center', rowHeight: 14 };
sheet.getRange(`B${first}:I${last}`).values = table;
sheet.getRange(`B${first}:I${last}`).format.rowHeight = 14;
sheet.getRange(`C${first}:I${last}`).format.horizontalAlignment = 'right';
sheet.getRange(`C${first}:C${last}`).setNumberFormat(money);
sheet.getRange(`D${first}:D${last}`).setNumberFormat('0.0%');
sheet.getRange(`E${first}:E${last}`).setNumberFormat(money);
sheet.getRange(`G${first}:G${last}`).setNumberFormat('0.0%');
sheet.getRange(`H${first}:H${last}`).setNumberFormat(deltaMoney);
sheet.getRange(`I${first}:I${last}`).setNumberFormat(deltaPercent);
for (const r of categories) {
  sheet.getRange(`A${r}`).values = [['x']];
  sheet.getRange(`A${r}`).format.font = { name: font, size: 10, color: '#ACBCC8' };
  sheet.getRange(`B${r}:I${r}`).format = { fill: '#DAE8F1', font: { name: font, size: 10, bold: true, color: title }, verticalAlignment: 'center', rowHeight: 14 };
}
for (const item of audit) {
  const n = item.line;
  const label = sheet.getRange(`B${n}`);
  sheet.getRange(`B${n}:I${n}`).format.fill = '#F1F6FA';
  sheet.getRange(`C${n}:E${n}`).format.font = { ...normal, bold: true };
  label.format.font = { ...sourceFont, bold: true };
  label.format.wrapText = true;
  if (String(label.values[0][0]).length > 73) label.format.autofitRows();
  sheet.getRange(`D${n}`).formulas = [[`=IF(OR(C${n}="",E${n}=""),"n.a.",IFERROR((E${n}-C${n})/C${n},"n.a."))`]];
  const low = item.offers[0].row, high = item.offers.at(-1).row;
  for (const offer of item.offers) {
    const r = offer.row;
    const cell = sheet.getRange(`F${r}`);
    cell.format.font = sourceFont;
    cell.setNumberFormat(`#,##0" ₸ (${offer.seller.replaceAll('"', '')})"`);
    if (item.offers.length > 1) {
      sheet.getRange(`B${r}`).formulas = [[`=IF(AND(F${r}>0,F${r}=MIN($F${low}:$F${high})),"Лучшая из проверенных цен","")`]];
      sheet.getRange(`B${r}`).format.font = { name: font, size: 10, italic: true, color: '#24634A' };
    }
    sheet.getRange(`G${r}:I${r}`).formulas = [[
      `=IF(OR(C${n}="",F${r}=""),"n.a.",IFERROR((F${r}-C${n})/C${n},"n.a."))`,
      `=IF(OR(E${n}="",F${r}=""),"",E${n}-F${r})`,
      `=IF(H${r}="","n.a.",IFERROR(H${r}/F${r},"n.a."))`,
    ]];
  }
}
const comparison = sheet.getRange(`H${first}:I${last}`).conditionalFormats;
comparison.add('cellIs', { operator: 'lessThan', formula: 0, format: { fill: '#93F05A', font: { bold: true, color: '#00551D' } } });
comparison.add('cellIs', { operator: 'greaterThan', formula: 0, format: { fill: '#FF8A8A', font: { bold: true, color: '#8B0012' } } });
sheet.freezePanes.freezeRows(8);
book.recalculate();
const item = audit.find(record => record.offers.length >= 2);
const [best, next] = item.offers;
const test = sheet.getRange(`F${next.row}`);
test.values = [[best.price - 1]];
book.recalculate();
if (sheet.getRange(`B${next.row}`).values[0][0] !== 'Лучшая из проверенных цен' || sheet.getRange(`H${next.row}`).values[0][0] !== item.club - best.price + 1) throw new Error('Ranking and differences did not update');
test.values = [[next.price]];
book.recalculate();
const errors = await book.inspect({ kind: 'match', searchTerm: '#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!', options: { useRegex: true, maxResults: 10 } });
console.log(errors.ndjson);
const panels = [['top', 'A1:I24'], ['periphery', `A${categories.at(-4)}:I${categories.at(-4)+16}`]];
if (extended) {
  for (const [index, at] of categories.slice(-4).entries()) panels.push([`new-${index+1}`, `A${at}:I${Math.min(at+15,last)}`]);
}
for (const [id, range] of panels) {
  const image = await book.render({ sheetName: sheet.name, range, scale: 1, format: 'png' });
  await fs.writeFile(path.join(work, `stacked-${id}.png`), new Uint8Array(await image.arrayBuffer()));
}
const file = await SpreadsheetFile.exportXlsx(book);
await file.save(path.join(work, 'stacked-market-raw.xlsx'));
await fs.writeFile(path.join(work, 'stacked-market-links.json'), JSON.stringify(links));
await fs.writeFile(path.join(work, 'stacked-market-audit.json'), JSON.stringify(audit));
console.log(JSON.stringify({ products: audit.length, offers: audit.reduce((sum, x) => sum + x.offers.length, 0), last }));
