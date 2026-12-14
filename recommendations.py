"""Read-only parity calculations for each city."""
import os
import time
import logging
from copy import copy
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from html import escape
from urllib.parse import urlencode

from category_prices import comparable_dates, seller_offers
from p1_club_prices import CITY_NAMES, load_snapshot
from p1_special_prices import load_special_prices
from regional_prices import currency, competitor_price
from whitewind_stock import read_stock


def limits(special, loan, purchase, target, current):
    lower = os.getenv("OVER_SPECIAL_FACTOR")
    upper = os.getenv("OVER_LOAN_FACTOR")
    if not lower or not upper:
        return None, None, None, "Нет настроек границ"
    low = (special * Decimal(lower)).to_integral_value(rounding=ROUND_CEILING) if special else None
    high = (loan * Decimal(upper)).to_integral_value(rounding=ROUND_FLOOR) if loan else None
    if not low or not high:
        return low, high, None, "Нет спеццены" if not low else "Нет priceLoan"
    if low > high:
        return low, high, None, "Конфликт границ"
    if target >= current:
        return low, high, None, "Снижение не нужно"
    proposal = max(low, min(high, target.to_integral_value(rounding=ROUND_FLOOR)))
    if proposal >= current:
        return low, high, None, "Нижний порог"
    if purchase and proposal < purchase:
        return low, high, None, "Ниже закупочной"
    return low, high, proposal, "Нижний порог" if target < low else "Верхний порог" if target > high else "Паритет"


pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="recommendations")


def calculate(snapshot):
    work = snapshot.p1_path.parent
    data = load_snapshot(work)
    offers = {key: [] for key in CITY_NAMES}
    for sku, city, offer in snapshot.city_offers(read_stock(snapshot.whitewind_stock.cache),snapshot.catalog):
        if city in offers and offer.get("price") and comparable_dates(data.get("checked"),offer["checked"]):
            offers[city].append((sku,offer))
    return time.monotonic(), data, load_special_prices(work), {k:seller_offers(v) for k,v in offers.items()}


def prepare(desk):
    if desk.report_job and desk.report_job.done():
        try:
            desk.report = desk.report_job.result()
        except Exception:
            logging.exception("Recommendation refresh failed")
            desk.report_failure = time.monotonic()
        desk.report_job = None
    if desk.report_job or desk.loading or (desk.report and time.monotonic()-desk.report[0]<120):
        return
    if time.monotonic()-getattr(desk,"report_failure",-60)<30:
        return
    snapshot = copy(desk)
    snapshot.rows = desk.rows.copy()
    snapshot.decisions = desk.decisions.copy()
    snapshot.removed_urls = desk.removed_urls.copy()
    snapshot.dns_catalog = copy(desk.dns_catalog)
    snapshot.dns_catalog.previous = desk.dns_catalog.previous.copy()
    desk.report_job = pool.submit(calculate,snapshot)


def render(desk, params):
    desk.report_requested = True
    report = desk.report
    if not report:
        phase = "Обновляем каталог OVER" if desk.loading else "Сравниваем предложения по городам"
        if not desk.loading and not desk.report_job:
            phase = "Не удалось получить данные. Повтор через 30 секунд"
        return f'''<!doctype html><html lang="ru"><meta charset="utf-8"><meta http-equiv="refresh" content="4">
        <title>Рекомендации · Over Club Price</title><link rel="stylesheet" href="/app.css"><body>
        <!-- site-header --><main><h1>Рекомендации по клубной цене</h1><section class="panel">
        <p class="category-note">{phase}… Страница обновится автоматически.</p></section></main></body></html>'''.encode()
    _, data, specials, by_city = report
    city = params.get("city","almaty")
    if city not in CITY_NAMES:
        city = "almaty"
    q = params.get("q","").strip()
    all_rows = params.get("show") == "all"
    quotes = by_city[city]
    rows = []
    for sku, sellers in quotes.items():
        item = desk.catalog.get(sku,{})
        title = item.get("name") or sku
        if q.casefold() not in " ".join([sku,title,item.get("article") or "",item.get("category") or ""]).casefold():
            continue
        current = Decimal(data.get("prices",{}).get(sku,"0"))
        best = min(sellers.values(),key=lambda v:v["price"])
        target = best["price"]
        if not current or (current<=target and not all_rows):
            continue
        rows.append((current-target,sku,title,current,best,target))
    rows.sort(key=lambda r:(-r[0],r[1]))
    total = len(rows)
    page = min(max(1,int(params.get("page","1"))),max(1,(total+49)//50))
    rendered = []
    for _,sku,title,current,best,target in rows[(page-1)*50:page*50]:
        purchase = Decimal(data.get("regions",{}).get(sku,{}).get(city,{}).get("purchase") or "0")
        special, stamp = specials.get(sku,(None,None))
        if not comparable_dates(data["checked"],stamp):
            special = None
        low, high, proposal, reason = limits(special, Decimal(data.get("loans",{}).get(sku,"0")),purchase,target,current)
        if max(current,target)>2*min(current,target):
            proposal,reason = None,"Проверить пару"
        gap = (current-target)*100/current
        markup = f"{(proposal/purchase-1)*100:.1f}%" if purchase and proposal else "—"
        money = lambda x: currency(x) if x else "—"
        values = [f'<a class="link" href="/prices?{urlencode({"q":sku})}">{escape(title)}</a><small class="sub">{escape(sku)}</small>',
                  currency(current),competitor_price(best),f"{max(0,gap):.1f}%",money(purchase),money(low),money(high),
                  money(proposal),markup,reason]
        rendered.append("<tr>"+"".join(f"<td>{v}</td>" for v in values)+"</tr>")
    def link(n,label):
        return f'<a class="link" href="?{escape(urlencode(dict(params,page=n)))}">{label}</a>' if 0 < n <= (len(rows)+49)//50 else ""
    options = "".join(f'<option value="{key}" {"selected" if city==key else ""}>{label}</option>' for key,label in CITY_NAMES.items())
    body = "".join(rendered) or '<tr><td colspan="10">Нет подходящих предложений с подтверждённым наличием.</td></tr>'
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8"><title>Рекомендации · Over Club Price</title>
    <link rel="stylesheet" href="/app.css"><body><!-- site-header --><main class="regional-main">
    <h1>Рекомендации по клубной цене</h1><section class="panel">
    <form class="regional-filters"><label>Город<select name="city">{options}</select></label>
    <label>Категория, товар или SKU<input name="q" value="{escape(q)}"></label>
    <label>Выборка<select name="show"><option>OVER дороже</option><option value="all" {"selected" if all_rows else ""}>Все сравнимые</option></select></label>
    <button class="primary">Показать</button></form>
    <p class="category-note">P1 за {escape(data.get("checked","—"))}. Общая клубная цена, минимум конкурентов и закупочная по выбранному городу.
    Цель — паритет. Границы рассчитываются по priceSpecial и priceLoan с заданными коэффициентами. Без обеих границ рекомендации нет. Запись в P1 отключена.</p>
    <p class="category-note">{len(rows)} SKU · {link(page-1,"Назад")} Страница {page} {link(page+1,"Далее")}</p>
    <div class="regional-scroll"><table class="regional-table"><thead><tr>
    <th>Товар</th><th>Клубная</th><th>Конкурент</th><th>Снижение до паритета</th><th>Закупочная</th><th>Низ</th><th>Верх</th>
    <th>Предложение</th><th>Наценка после</th><th>Причина</th></tr></thead><tbody>{body}</tbody></table></div>
    </section></main></body></html>""".encode()
