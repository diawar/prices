'use strict'
const assert = require('node:assert/strict')
const fs = require('node:fs')
const catalog = require('./catalog.cjs')
const original = process.cwd()
const temp = fs.mkdtempSync(
  require('path').join(require('os').tmpdir(), 'dns-test-'),
)
process.chdir(temp)
try {
  const key = '2026-12-14-06',
    db = catalog(key)
  const city = 'Алматы',
    url = '/catalog/1234567890123456/sample/'
  const group = { url: '/catalog/', city, links: [url] }
  const list = {
    url,
    city,
    n: 1,
    rows: [['0123456789abcdef', 'Товар', '12345']],
  }
  assert.throws(() => db.add(list))
  assert.throws(() => db.add({ ...group, links: ['/catalog/markdown/'] }))
  assert.throws(() =>
    db.add({ ...group, links: ['/catalog/1234567890123456/markdown/'] }),
  )
  db.add(group)
  assert.throws(() => db.add({ ...list, city: 'Астана' }))
  assert.throws(() => db.add({ ...list, n: 2 }))
  assert.throws(() =>
    db.add({ ...list, n: 2, rows: [...list.rows, ...list.rows] }),
  )
  assert.throws(() =>
    db.add({ ...list, rows: [['0123456789abcdef', 'Товар', '0']] }),
  )
  const mixed = [...list.rows, ['1123456789abcdef', 'Товар без цены', '']]
  assert.throws(() => db.check({ ...list, n: 2, rows: mixed }))
  assert.doesNotThrow(() => db.check({ ...list, n: 2, rows: mixed, unpriced: 1 }))
  assert.throws(() => db.check({ ...list, rows: [mixed[1]], unpriced: 1 }))
  assert.throws(() => db.finish(), /необработанные/)
  fs.appendFileSync(db.dir + '/data.jsonl', '{"url":')
  const restored = catalog(key, true)
  assert.deepEqual(restored.left(), [url])
  restored.add(list)
  const final = catalog(key)
  assert.equal(final.pages.size, 2)
  assert.equal(final.left().length, 0)
  assert.throws(() => final.finish(), /уменьшение/)
  assert(!fs.existsSync(db.out + '.zip'))
  console.log(
    'OK: scope, city, markdown, count, duplicates, zero, incomplete, crash recovery, export guard',
  )
} finally {
  process.chdir(original)
  fs.rmSync(temp, { recursive: true, force: true })
}
