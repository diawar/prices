const watchSeller = document.getElementById("watchSeller");
const watchToggle = document.getElementById("watchToggle");
const watchRun = document.getElementById("watchRun");
const watchStatus = document.getElementById("watchStatus");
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

  const signature = JSON.stringify([state.shops, state.changes]);
  if (dataSignature === signature) return;
  dataSignature = signature;
  if (watchSeller.options.length === 1) {
    for (const shop of state.shops) watchSeller.add(new Option(shop.name, shop.shop));
  }
  document.getElementById("watchShops").replaceChildren(...state.shops.map(shop => {
    const failures = [];
    if (shop.failed) failures.push(shop.failed + " не проверено");
    if (shop.skipped) failures.push(shop.skipped + " пропущено");
    if (shop.issue) failures.push(shop.issue);
    return rowFor([
      shop.name, (shop.successful ?? "—") + " / " + shop.tracked, shop.changed ?? "—",
      formatTime(shop.checked), formatTime(shop.last_change), failures.join(" · ") || "—",
    ]);
  }));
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
request();
setInterval(() => { if (!document.hidden) request(); }, 8000);
