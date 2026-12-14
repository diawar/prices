const watchSeller = document.getElementById("watchSeller");
const watchToggle = document.getElementById("watchToggle");
const watchRun = document.getElementById("watchRun");
const watchStatus = document.getElementById("watchStatus");
const dnsRun = document.getElementById("dnsCatalogRun");
const dnsImport = document.getElementById("dnsCatalogImport");
const dnsFile = document.getElementById("dnsCatalogFile");
const dnsStatus = document.getElementById("dnsCatalogStatus");
const timezone = "Asia/Qyzylorda";
const dateTime = new Intl.DateTimeFormat("ru-KZ", {
  timeZone: timezone, day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
});
const money = new Intl.NumberFormat("ru-KZ", {maximumFractionDigits: 2});
const signed = new Intl.NumberFormat("ru-KZ", {maximumFractionDigits: 1, signDisplay: "always"});
let recent = [];
let snapshot = null;
let dataSignature = "";
let busy = false;
let dnsBusy = false;
let dnsError = "";

function formatTime(value) {
  return value ? dateTime.format(new Date(value)) : "—";
}

function rowFor(values) {
  const row = document.createElement("tr");
  values.forEach((value, index) => {
    const cell = document.createElement(index ? "td" : "th");
    if (!index) cell.scope = "row";
    if (value instanceof Node) cell.append(value);
    else cell.textContent = value;
    row.append(cell);
  });
  return row;
}

function emptyRow(columns, text) {
  const row = document.createElement("tr");
  const cell = document.createElement("td");
  cell.colSpan = columns;
  cell.className = "empty";
  cell.textContent = text;
  row.append(cell);
  return row;
}

function renderChanges() {
  const rows = recent.filter(change => !watchSeller.value || change.shop === watchSeller.value);
  document.getElementById("watchChanges").replaceChildren(...(rows.length ? rows.map(change => {
    const product = document.createElement("div");
    const link = document.createElement("a");
    link.className = "link";
    link.href = change.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = change.name;
    const meta = document.createElement("small");
    meta.className = "sub";
    meta.textContent = [change.article, change.category].filter(Boolean).join(" · ");
    product.append(link, meta);
    const difference = Number(change.new_amount) - Number(change.old_amount);
    const sign = difference < 0 ? "−" : "+";
    return rowFor([
      change.seller, product, money.format(change.old_amount) + " ₸", money.format(change.new_amount) + " ₸",
      sign + money.format(Math.abs(difference)) + " ₸ · " + signed.format(difference / Number(change.old_amount) * 100) + "%",
      formatTime(change.previous_at), formatTime(change.detected_at),
    ]);
  }) : [emptyRow(7, "Изменения пока не зафиксированы.")]));
}

function render(state) {
  snapshot = state;
  watchRun.disabled = busy || state.running;
  watchToggle.disabled = busy;
  watchToggle.textContent = state.enabled ? "Приостановить" : "Начать наблюдение";
  const eta = state.next_in == null ? "" : " Следующая проверка около " +
    new Intl.DateTimeFormat("ru-KZ", {timeZone: timezone, hour: "2-digit", minute: "2-digit"})
      .format(new Date(Date.now() + state.next_in * 1000)) + ".";
  const line = state.problem || (state.running ? "Идёт проверка магазинов…" :
    state.enabled ? "Наблюдение включено." + eta : "Наблюдение приостановлено.");
  if (watchStatus.textContent !== line) watchStatus.textContent = line;
  const dns = state.dns_catalog || {};
  dnsRun.disabled = dnsBusy || dns.running || !dns.can_run;
  dnsImport.disabled = dnsBusy;
  const archive = dns.date ? `Архив ${dns.date} · ${dns.hour}:00. Товаров ${money.format(dns.products)}, связано с OVER ${money.format(dns.linked)}. В наличии с ценой ${money.format(dns.available)}. В сравнение попадают только подтверждённые предложения.`
    : "Готовой выгрузки пока нет.";
  const unpriced = dns.without_price ? `Без отображённой цены ${money.format(dns.without_price)}. Связано с OVER и есть цена ${money.format(dns.linked_prices)}.` : "";
  const run = dns.running ? "Парсер выполняет сбор." : dns.exit ? "Сбор завершился с ошибкой. Последняя полная выгрузка сохранена." : "";
  const missingRuntime = dns.can_run ? "" : "Для запуска на этом сервере нужен Electron для Windows.";
  const schedule = dns.scheduled ? `Автосбор ежедневно в ${state.daily.time}.` : "Запуск вручную.";
  dnsStatus.textContent = [dnsError, run, archive, unpriced, schedule, dns.error, missingRuntime].filter(Boolean).join(" ");

  const signature = JSON.stringify([state.shops, state.changes, state.catalog_counts, state.daily, state.p1, state.discovery]);
  if (dataSignature === signature) return;
  dataSignature = signature;
  if (watchSeller.options.length === 1) {
    for (const shop of state.shops) watchSeller.add(new Option(shop.name, shop.shop));
  }
  const counts = state.catalog_counts || {};
  const shops = [...state.shops, {shop: "kaspi", name: "Kaspi"}];
  document.getElementById("watchShops").replaceChildren(...shops.map(shop => {
    const catalog = counts[shop.shop] || {};
    const failures = [];
    if (shop.failed) failures.push(shop.failed + " не проверено");
    if (shop.skipped) failures.push(shop.skipped + " пропущено");
    if (shop.issue) failures.push(shop.issue);
    const history = document.createElement("div");
    history.textContent = shop.rounds ? `${shop.changing_rounds} / ${shop.rounds}` : "—";
    if (shop.tracking_since) {
      const note = document.createElement("small");
      note.className = "sub";
      note.textContent = `с ${formatTime(shop.tracking_since)}`;
      if (shop.incomplete_rounds) note.textContent += ` · неполных ${shop.incomplete_rounds}`;
      history.append(note);
    }
    return rowFor([
      shop.name, catalog.products == null ? "—" : money.format(catalog.products),
      catalog.linked == null ? "—" : money.format(catalog.linked),
      shop.tracked == null ? "—" : (shop.successful ?? "—") + " / " + shop.tracked, shop.changed ?? "—",
      formatTime(shop.checked), formatTime(shop.last_change), history, failures.join(" · ") || "—",
    ]);
  }));
  const discovery = state.discovery || [];
  document.getElementById("discoveryPanel").hidden = !discovery.length;
  document.getElementById("discoverySources").replaceChildren(...discovery.map(item =>
    rowFor([item.name, [item.phase, item.issue].filter(Boolean).join(" · "), money.format(item.scanned),
      money.format(item.added), money.format(item.new_pending), money.format(item.repeats), money.format(item.failed),
      formatTime(item.finished), formatTime(item.due * 1000)])));
  const daily = state.daily || {};
  document.getElementById("dailyStatus").textContent = daily.enabled
    ? `Каждый день в ${daily.time} по времени Казахстана. Следующий запуск ${formatTime(daily.next)}.${daily.started ? " Последний запуск " + formatTime(daily.started) + "." : ""}`
    : "Расписание выключено.";
  const p1 = state.p1 || {};
  const p1Status = document.getElementById("p1ConnectionStatus");
  p1Status.hidden = !p1.checked;
  if (p1.checked) {
    const method = p1.direct ? "Напрямую из P1" : "Из P1 через прежнюю интеграцию";
    p1Status.textContent = `${method} загружено ${money.format(p1.total)} SKU · ${formatTime(p1.checked)}.`;
  }
  const statuses = {waiting: "В очереди", running: "Обновляется", done: "Завершено", incomplete: "Неполное обновление", interrupted: "Прервано"};
  document.getElementById("dailySources").replaceChildren(...(daily.sources || []).map(source =>
    rowFor([source.name, statuses[source.state] || "Ожидает первого запуска", source.detail || "—"])));
  recent = state.changes;
  renderChanges();
}

async function request(action) {
  if (busy) return;
  busy = true;
  if (action) watchToggle.disabled = watchRun.disabled = true;
  try {
    const response = await fetch("/api/price-watch", action ? {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action}),
    } : undefined);
    const state = await response.json();
    if (!response.ok) throw new Error(state.error || "Не удалось загрузить проверку.");
    busy = false;
    render(state);
  } catch (error) {
    busy = false;
    watchStatus.textContent = error.message;
    watchRun.disabled = Boolean(snapshot?.running);
    watchToggle.disabled = false;
  }
}

watchSeller.addEventListener("change", renderChanges);
watchRun.addEventListener("click", () => request("check"));
watchToggle.addEventListener("click", () => request(snapshot?.enabled ? "pause" : "start"));
async function updateDns(file) {
  if (dnsBusy) return;
  dnsBusy = true;
  dnsError = "";
  dnsRun.disabled = dnsImport.disabled = true;
  try {
    const response = await fetch(file ? "/api/dns-catalog/import" : "/api/dns-catalog/run", {
      method: "POST",
      headers: file ? {"Content-Type": "application/zip", "X-Filename": encodeURIComponent(file.name)} : {"Content-Type": "application/json"},
      body: file || "{}",
    });
    const state = await response.json();
    if (!response.ok) throw new Error(state.error || "Не удалось обновить DNS.");
    dnsBusy = false;
    render(state);
  } catch (error) {
    dnsError = error.message;
    dnsBusy = false;
    if (snapshot) render(snapshot);
    else dnsStatus.textContent = dnsError;
  }
}
dnsRun.addEventListener("click", () => updateDns());
dnsImport.addEventListener("click", () => dnsFile.click());
dnsFile.addEventListener("change", () => {
  const [file] = dnsFile.files;
  if (file) void updateDns(file);
  dnsFile.value = "";
});
request();
setInterval(() => { if (!document.hidden) request(); }, 8000);
