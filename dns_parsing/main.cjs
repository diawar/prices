'use strict'
const { app, BrowserWindow, session } = require('electron')
const fs = require('node:fs'),
  path = require('node:path')
const sleep = require('node:timers/promises').setTimeout
const work = path.resolve(process.env.OVER_DNS_WORK || __dirname)
fs.mkdirSync(work, { recursive: true })
process.chdir(work)
app.setPath('userData', path.join(work, 'dns-profile'))
if (!app.requestSingleInstanceLock()) {
  app.exit(2)
  return
}
app.on('window-all-closed', () => {})
const origin = 'https://www.dns-shop.kz'
const now = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Almaty',
  hourCycle: 'h23',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
}).format(new Date())
const key =
  process.env.DNS_SLOT ||
  now.slice(0, 10) + (Number(now.slice(-2)) >= 18 ? '-18' : '-06')
const db = require('./catalog.cjs')(key, true)
function log(...args) {
  const line = [new Date().toISOString(), ...args].join(' ')
  console.log(line)
  fs.appendFileSync(db.dir + '/events.log', line + '\n')
}
function inspect() {
  const cards = document.querySelectorAll('.catalog-product')
  const n = Number(
    document.body.innerText
      .match(/(?:^|\n)([\d  ]+) товар(?:а|ов)?(?:\n|$)/)?.[1]
      ?.replace(/\D/g, ''),
  )
  const city = document
    .querySelector('.header-top-menu__city-selector')
    ?.innerText.trim()
  const links = cards.length
    ? []
    : [
        ...new Set(
          [...document.querySelectorAll('a[href*="/catalog/"]')]
            .filter(
              (a) =>
                a.origin === location.origin &&
                (a.closest(
                  '.subcategory,.subcategories,[class*="subcategory__"]',
                ) ||
                  a.className.includes('subcategory')) &&
                /^\/catalog\/(?:recipe\/)?[a-f0-9]{16}\/[a-z0-9_-]+\/$/.test(
                  a.pathname,
                ) &&
                !a.pathname.includes('/markdown/'),
            )
            .map((a) => a.pathname),
        ),
      ]
  return {
    city,
    links,
    n,
    count: cards.length,
    prices: document.querySelectorAll('.catalog-product .product-buy__price')
      .length,
    title: document.title,
  }
}
function extract() {
  return [...document.querySelectorAll('.catalog-product')].map((c) => {
    const a = c.querySelector('a.catalog-product__name')
    const price = c.querySelector('.product-buy__price')
    const source = a?.origin === location.origin && /^\/product\/[a-f0-9]{16}\/[a-z0-9_-]+\/$/.test(a.pathname)
      ? a.origin + a.pathname : ''
    return [
      a?.pathname.match(/^\/product\/(?:analog\/)?([a-f0-9]{16})\//)?.[1],
      a?.innerText,
      price ? price.innerText.trim().match(/^([\d\s]+)₸/)?.[1].replace(/\D/g, '') : '',
      source,
      /^(?:В наличии(?: в \d+ магазинах?)?|В наличии в магазине|Самовывоз сегодня)(?:\s|$)/im.test(c.innerText) &&
        !/нет в наличии|под заказ|предзаказ/i.test(c.innerText) ? 'yes' : '',
    ]
  })
}
function windowForDNS() {
  const w = new BrowserWindow({
    show: process.argv.includes('--visible'),
    width: 1440,
    height: 950,
    webPreferences: {
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
      backgroundThrottling: false,
    },
  })
  w.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  w.webContents.on('will-navigate', (e, u) => {
    if (new URL(u).origin !== origin) e.preventDefault()
  })
  return w
}
async function read(w, url, allowUnpriced = false) {
  const p = w.webContents
  const run = (fn) => p.executeJavaScript('(' + fn.toString() + ')()')
  const ready = new Promise((resolve) => p.once('dom-ready', resolve))
  await Promise.race([
    ready,
    p.loadURL(origin + url + (url === '/catalog/' ? '?city=almaty' : '')),
  ])
  let last = Date.now(),
    progress = 0,
    scrolled = 0
  for (;;) {
    const info = await run(inspect)
    const { city, links, n, count, prices, title } = info
    if (
      /Just a moment|Один момент|Captcha/i.test(title) &&
      Date.now() - last > 20000
    )
      throw Error('Cloudflare ' + title)
    if (city && city !== 'Алматы') throw Error('Город ' + city)
    if (city && new URL(p.getURL()).pathname !== url) throw Error('Redirect')
    if (city && !count && !n && links.length) {
      const normal = links.filter((x) => !x.includes('/recipe/'))
      return { url, city, links: normal.length ? normal : links }
    }
    if (city && n && prices === n && count === n) {
      const rows = await run(extract)
      if ((await run(inspect)).city !== city) throw Error('Город изменился')
      return { url, city, n, rows }
    }
    if (prices > progress) {
      progress = prices
      last = Date.now()
    }
    if (Date.now() - last > 32000) {
      if (allowUnpriced && city && n && count === n && prices > 0 && prices < n) {
        const rows = await run(extract)
        if ((await run(inspect)).city !== city) throw Error('Город изменился')
        const unpriced = rows.filter((row) => row[2] === '').length
        return { url, city, n, rows, unpriced }
      }
      throw Error(JSON.stringify({ ...info, links: links.length }))
    }
    if (n > count && count && Date.now() - scrolled > 850) {
      await p.executeJavaScript(
        'window.scrollTo(0,document.documentElement.scrollHeight)',
      )
      scrolled = Date.now()
    }
    await sleep(350)
  }
}
const active = new Set(),
  tries = new Map()
let stop = false
async function worker() {
  let w = windowForDNS()
  try {
    while (!stop) {
      const left = db
        .left()
        .filter((u) => (tries.get(u) || 0) < 3 && !active.has(u))
        .sort((a, b) => (tries.get(a) || 0) - (tries.get(b) || 0))
      if (!left.length) {
        if (!active.size) return
        await sleep(500)
        continue
      }
      const url = left[0]
      active.add(url)
      let timer
      try {
        const record = await Promise.race([
          read(w, url, (tries.get(url) || 0) >= 2),
          new Promise((_, reject) => {
            timer = setTimeout(() => reject(Error('timeout')), 600000)
          }),
        ])
        db.add({ ...record, at: new Date().toISOString() })
        if (record.unpriced) log('NO_PRICE', url, record.unpriced)
        const { done, remaining, lists } = db.status()
        if (
          done <= 5 ||
          done % 20 === 0 ||
          remaining < 5 ||
          (lists === 1 && record.rows)
        )
          log(done, remaining, lists, url, record.n || record.links.length)
      } catch (e) {
        log('ERROR', url, e.message.slice(0, 300))
        tries.set(url, (tries.get(url) || 0) + 1)
        if (/Cloudflare|Город|ENOSPC|429/.test(e.message)) stop = true
        if (!w.isDestroyed()) w.destroy()
        if (stop) return
        w = windowForDNS()
        await sleep(3000)
      } finally {
        clearTimeout(timer)
        active.delete(url)
      }
      await sleep(500)
    }
  } finally {
    if (!w.isDestroyed()) w.destroy()
  }
}
app
  .whenReady()
  .then(async () => {
    session.defaultSession.setPermissionRequestHandler((_w, _p, cb) =>
      cb(false),
    )
    const checkPrices = process.argv.includes('--check-prices')
    if (process.argv.includes('--check-root') || checkPrices) {
      const window = windowForDNS()
      try {
        let sample = await read(window, '/catalog/')
        if (checkPrices) {
          for (let depth = 0; sample.links && depth < 4; depth++) {
            const next = sample.links.find((url) => /termopast|komplektuus|ohlazden/i.test(url)) || sample.links[0]
            sample = await read(window, next)
          }
          if (!sample.rows?.length) throw Error('No product list found in the checked catalogue branch')
        }
        db.check(sample)
        log("CHECK", JSON.stringify({ city: sample.city, section: sample.url, sections: sample.links?.length, products: sample.rows?.length, available: sample.rows?.filter(r => r[4]).length }))
      } finally {
        window.destroy()
      }
      return
    }
    log('START', key, db.pages.size)
    if (fs.existsSync(db.out + '.zip')) return log('Already exported')
    await Promise.all([worker(), worker(), worker()])
    if (db.left().length)
      throw Error(
        'Remaining ' + db.left().length + ' ' + db.left().slice(0, 5).join(','),
      )
    db.finish()
    log('DONE', db.out)
  })
  .then(() => app.exit(0))
  .catch((e) => {
    log('FAILED', e.stack)
    app.exit(1)
  })
