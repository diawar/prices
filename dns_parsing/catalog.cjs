'use strict'
const fs = require('node:fs'),
  { execFileSync } = require('node:child_process')
const origin = 'https://www.dns-shop.kz',
  root = '/catalog/'
module.exports = function catalog(key, repair = false) {
  if (!/^\d{4}-\d{2}-\d{2}-(06|18)$/.test(key)) throw Error('Invalid slot')
  const dir = 'runs/' + key,
    out = 'outputs/DNS-Almaty-' + key
  fs.mkdirSync(dir, { recursive: true })
  fs.mkdirSync('outputs', { recursive: true })
  const log = dir + '/data.jsonl',
    valid = (s) =>
      typeof s === 'string' &&
      !s.includes('/markdown/') &&
      /^\/catalog\/(?:recipe\/)?[a-f0-9]{16}\/[a-z0-9_-]+\/$/.test(s)
  const pages = new Map(),
    expected = new Set([root])
  function check(b) {
    if (!(b.url === root || valid(b.url)) || b.city !== 'Алматы')
      throw Error('Неверный адрес или город')
    if (b.links) {
      if (
        !Array.isArray(b.links) ||
        !b.links.length ||
        b.links.some((x) => !valid(x))
      )
        throw Error('Недопустимый раздел')
      return
    }
    if (
      !Array.isArray(b.rows) ||
      !b.rows.length ||
      b.rows.length !== Number(b.n) ||
      new Set(b.rows.map((r) => r[0])).size !== b.rows.length
    )
      throw Error('Счётчик DNS не совпал')
    const unpriced = b.rows.filter((r) => r[2] === '').length
    if (unpriced !== (b.unpriced ?? 0) || unpriced === b.rows.length)
      throw Error('Счётчик карточек без цены не совпал')
    for (const [id, name, p] of b.rows)
      if (
        !/^[a-f0-9]{16}$/.test(id) ||
        typeof name !== 'string' ||
        !name.trim() ||
        (p !== '' && (typeof p !== 'string' || !/^[1-9]\d{0,9}$/.test(p)))
      )
        throw Error('Ошибка цены или идентификатора')
  }
  function add(b, write = true) {
    if (!expected.has(b.url)) throw Error('Раздел вне каталога')
    check(b)
    if (write) fs.appendFileSync(log, JSON.stringify(b) + '\n', { flush: true })
    pages.set(b.url, b)
    for (const link of b.links || []) expected.add(link)
  }
  if (fs.existsSync(log)) {
    const data = fs.readFileSync(log),
      end = data.lastIndexOf(10) + 1
    for (const line of data
      .subarray(0, end)
      .toString()
      .split('\n')
      .filter(Boolean))
      add(JSON.parse(line), false)
    if (repair && end < data.length) {
      fs.writeFileSync(log + '.partial-' + Date.now(), data.subarray(end))
      fs.truncateSync(log, end)
    }
  }
  const left = () => [...expected].filter((x) => !pages.has(x))
  function status() {
    const q = left(),
      lists = [...pages.values()].filter((b) => b.rows)
    return { key, done: pages.size, remaining: q.length, lists: lists.length }
  }
  function finish() {
    if (left().length)
      throw Error('Остались необработанные разделы: ' + left().length)
    const items = new Map(),
      audit = []
    for (const b of pages.values())
      if (b.rows) {
        const unpriced = b.unpriced ?? 0
        audit.push([origin + b.url, Number(b.n), b.rows.length - unpriced, unpriced])
        for (const [id, name, p, source, stock] of b.rows) {
          const previous = items.get(id)
          if (previous?.[2] && p === '') continue
          if (previous?.[2] && previous[2] !== Number(p))
            throw Error('Цены расходятся: ' + id)
          items.set(id, [
            id,
            name.replace(/\s+/g, ' ').trim(),
            p === '' ? '' : Number(p),
            'Алматы',
            b.date || key.slice(0, 10),
            typeof source === 'string' && new RegExp('^https://www\\.dns-shop\\.kz/product/' + id + '/[a-z0-9_-]+/$').test(source)
              ? source : items.get(id)?.[5] || '',
            stock === 'yes' ? 'yes' : '',
          ])
        }
      }
    const priced = [...items.values()].filter((item) => item[2] !== '').length
    if (priced < 40000 || audit.length < 900)
      throw Error(
        'Заметное уменьшение каталога, проверьте полноту перед публикацией',
      )
    if (fs.existsSync(out) && fs.existsSync(out + '.zip')) {
      console.log('Уже готово', out)
      return
    }
    fs.mkdirSync(out, { recursive: true })
    const quote = (x) =>
      typeof x === 'number'
        ? x
        : '"' +
          String(x)
            .replace(/^[=+@-]/, (c) => "'" + c)
            .replaceAll('"', '""') +
          '"'
    const save = (name, head, rows) =>
      fs.writeFileSync(
        out + '/' + name + '.csv',
        '\uFEFF' +
          head +
          '\r\n' +
          rows.map((r) => r.map(quote).join(';')).join('\r\n') +
          '\r\n',
      )
    save(
      'Алматы',
      'uid;name;price_kzt;city;date;url;in_stock',
      [...items.values()].sort((a, b) => a[1].localeCompare(b[1], 'ru')),
    )
    save('Проверка', 'url;dns_count;valid_prices;without_price', audit)
    const tmp = out + '.' + Date.now() + '.tmp'
    execFileSync(
      'powershell.exe',
      [
        '-NoProfile',
        '-Command',
        '$ErrorActionPreference="Stop"; Add-Type -AssemblyName System.IO.Compression.FileSystem; [IO.Compression.ZipFile]::CreateFromDirectory("' +
          out +
          '","' +
          tmp +
          '")',
      ],
      { windowsHide: true },
    )
    fs.renameSync(tmp, out + '.zip')
    console.log(
      JSON.stringify({ out, products: items.size, priced, lists: audit.length }),
    )
  }

  return { add, status, finish, dir, out, pages, left, check }
}
