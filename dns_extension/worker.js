const ALARM = "over-club-price-dns";
const LOCAL = "http://127.0.0.1:8765/api/dns-browser/";
const DNS = "https://www.dns-shop.kz";
let running = false;

async function callApp(path, payload = {}) {
  const response = await fetch(LOCAL + path, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(8000),
  });
  if (!response.ok) throw new Error(`Over Club Price: HTTP ${response.status}`);
  return response.json();
}

function readCard(target) {
  if (location.href !== target.url) return null;
  const card = document.querySelector(".product-card-top");
  if (!card && /один момент|just a moment|access denied/i.test(document.title)) {
    return {waiting: "DNS требует проверки доступа в браузере"};
  }
  const buy = card?.querySelector(".product-card-top__buy");
  const availablePrice = buy?.querySelector(".product-buy__price");
  const priceText = availablePrice?.getClientRects().length ? availablePrice.innerText : "";
  const codes = (card?.innerText || "").split("\n").map(line => line.trim().replace(/^#\s*/, ""));
  const title = (document.querySelector("h1")?.innerText || "").toUpperCase();
  const article = title.split(/[^A-Z0-9#+/.-]+/).includes(target.article.toUpperCase());
  const shopPath = a => {
    const url = new URL(a.href);
    return url.origin === location.origin && /^\/shops\/[^/]+\/?$/i.test(url.pathname) ? url.pathname : "";
  };
  const purchaseCities = [...(buy?.querySelectorAll("a[href]") || [])].map(shopPath).filter(Boolean);
  const header = document.querySelector(".base-header-wrapper, .header-desktop, header");
  const headerAlmaty = !!header && /Алматы/i.test(header.innerText) && [...header.querySelectorAll("a[href]")]
    .some(link => /^\/shops\/almaty\/?$/i.test(shopPath(link)));
  const city = purchaseCities.length ? purchaseCities.every(path => /^\/shops\/almaty\/?$/i.test(path)) : headerAlmaty;
  if (!article || !codes.includes(target.code)) return null;
  if (!city) return {waiting: "На карточке DNS не подтверждён город Алматы"};

  const result = {code: target.code, article: target.article, url: target.url, city: "almaty"};
  if (/^\s*\d[\d\s]*₸\s*$/u.test(priceText)) return {...result, price: priceText.replace(/\D/g, "")};
  if (codes.includes("Нет в наличии")) return {...result, unavailable: true};
  return null;
}

async function observe(tabId, target) {
  const url = new URL(target.url);
  if (url.origin !== DNS || !/^\/product\/[a-f0-9]+\/[^/]+\/$/.test(url.pathname) || url.search || url.hash) {
    return {code: target.code, error: "Некорректный адрес карточки DNS"};
  }
  await chrome.tabs.update(tabId, {url: url.href});
  const deadline = Date.now() + 24000;
  let error = "На витрине DNS не подтверждены цена и артикул";
  while (Date.now() < deadline) {
    try {
      const [{result}] = await chrome.scripting.executeScript({target: {tabId}, func: readCard, args: [target]});
      if (result?.waiting) error = result.waiting;
      else if (result) return result;
    } catch {
      // The new document is not ready or DNS has restricted access.
    }
    await new Promise(resolve => setTimeout(resolve, 900));
  }
  return {code: target.code, error};
}

async function check() {
  if (running) return;
  running = true;
  let tabId;
  try {
    const job = await callApp("claim");
    if (job.state !== "ready") return;
    tabId = (await chrome.tabs.create({url: "about:blank", active: false})).id;
    const results = [];
    for (const target of job.targets) {
      try { results.push(await observe(tabId, target)); }
      catch { results.push({code: target.code, error: "Браузер не открыл контрольную карточку DNS"}); }
    }
    await callApp("complete", {job: job.job, results});
  } catch (error) {
    console.debug(error.message);
  } finally {
    if (tabId !== undefined) await chrome.tabs.remove(tabId).catch(() => {});
    running = false;
  }
}

async function start() {
  if (!await chrome.alarms.get(ALARM)) await chrome.alarms.create(ALARM, {periodInMinutes: 1});
  await check();
}

chrome.alarms.onAlarm.addListener(alarm => { if (alarm.name === ALARM) void check(); });
chrome.runtime.onInstalled.addListener(() => void start());
chrome.runtime.onStartup.addListener(() => void start());
