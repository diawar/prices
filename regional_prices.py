"""Lowest observed in-stock competitor offer for each OVER SKU and city."""

import json
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from html import escape
from urllib.parse import urlencode, urlsplit, urlunsplit

from article_match import brand, is_cartridge, is_chip, is_smartphone, norm
from catalog_parser import SHOPS, price
from whitewind_stock import AVAILABLE, CITIES, stock_columns


PAGE_SIZE = 40
ALMATY_STOCK = re.compile(r"^склад:\s*(?:г\.\s*)?алматы\b")
ALMATY_PICKUP = re.compile(r"самовывоз.*\bалматы\b")
AS_OF_ZONE = timezone(timedelta(hours=5))


def product_url(value):
    try:
        location = urlsplit(value or "")
        if (location.scheme == "https" and location.hostname and not location.username
                and location.path.strip("/") and not re.search(r"(?:^|/)(?:search|poisk)(?:/|$)", location.path, re.I)):
            return value
    except ValueError:
        pass
    return ""


def observed_date(stamp):
    if not stamp:
        return ""
    try:
        saved = datetime.fromisoformat(stamp)
        return saved.astimezone(AS_OF_ZONE).date().isoformat() if saved.tzinfo else saved.date().isoformat()
    except ValueError:
        return ""


def city_stock(row, stock):
    if row["shop"] == "whitewind":
        statuses = stock_columns(row, stock)
        return tuple(city for city in CITIES if statuses[f"stock_{city}"] == AVAILABLE)
    if norm(row.get("availability")) not in {"в наличии", "instock"}:
        return ()
    note = norm(row.get("pickup_note"))
    if row["shop"] == "arondite" and ALMATY_STOCK.search(note):
        return ("almaty",)
    if row["shop"] == "directshop" and ALMATY_PICKUP.search(note):
        return ("almaty",)
    return ()


def checked_offer(row, city):
    url = product_url(row.get("url"))
    amount = price(row.get("price_kzt"))
    if not url or not amount:
        return None
    if row["shop"] == "whitewind" and city:
        parts = urlsplit(url)
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode({"city":city}), ""))
    return dict(price=Decimal(amount), seller=SHOPS[row["shop"]], url=url,
                checked=observed_date(row.get("checked_utc")))


def dated_checks(work):
    """Reuse previously checked regional offers with their original observation dates."""
    def load(name):
        file = work / name
        if file.is_file():
            return json.loads(file.read_text(encoding="utf-8-sig"))
        return None

    # The reviewed Astana set verified product variant and city stock.
    for sku, item in (load("ast3-reviewed.json") or {}).items():
        for offer in item.get("offers", []):
            if offer.get("seller") not in ("Technodom", "Liner.kz", "Rashodnik.kz", "SEGURO COMP",
                                           "Sulpak", "Белый Ветер"):
                continue
            note = norm(offer.get("condition"))
            if note.startswith("в наличии") and re.search(r"\bастан[аеы]\b",note):
                yield sku, "astana", "2026-12-08", item.get("article"), offer

    # Only city cards with an explicit availability check from the follow-up.
    for item in load("common_city_updated.json") or []:
        cities = item.get("city", [])
        if len(cities) != len(CITIES):
            continue
        for city, offer in zip(CITIES, cities):
            note = norm(offer.get("condition"))
            if not note.startswith("в наличии") or "под заказ" in note:
                continue
            if offer.get("seller") in ("Белый Ветер", "Directshop", "Arondite"):
                continue
            yield str(item.get("sku", "")), city, "2026-12-09", item.get("article"), {
                "price":offer.get("comp"), "seller":offer.get("seller"), "source":offer.get("url"),
            }

    previous = (load("extended-almaty-data.json") or {}).get("rows", [])
    for source in ("pav-verified.json", "pav-extra-sul.json", "pav3-direct.json"):
        for offer in load(source) or []:
            index = offer.get("i")
            if not isinstance(index, int) or not 0 <= index < len(previous):
                continue
            note = norm(offer.get("condition"))
            url = product_url(offer.get("source"))
            if (not url or not note.startswith("в наличии") or "под заказ" in note
                    or not ("павлодар" in note or "/pavlodar/" in urlsplit(url).path)):
                continue
            item = previous[index]
            part = norm(item.get("article"))
            title = norm(offer.get("offer_title") or offer.get("title"))
            if not part or not re.search(r"(?<![\w#+/-])" + re.escape(part) + r"(?![\w#+/-])", title):
                continue
            yield str(item.get("sku", "")), "pavlodar", "2026-12-08", item.get("article"), offer

    pavlodar_skus = load("pav4-missing.json") or {}
    for offer in load("pav4-final.json") or []:
        item = pavlodar_skus.get(str(offer.get("i")), {})
        if offer.get("seller") == "Белый Ветер" and offer.get("addresses"):
            yield str(item.get("sku", "")), "pavlodar", "2026-12-08", item.get("article"), offer


def regional_offers(catalog, rows, state, stock, work):
    whitewind_matches = {}

    for sku, city, checked, article, row in dated_checks(work):
        item = catalog.get(sku)
        if not item or not norm(article) or norm(item.get("article")) != norm(article) or is_chip(item):
            continue
        url = product_url(row.get("source"))
        amount = price(row.get("price"))
        seller = row.get("seller")
        if not (url and amount and seller):
            continue
        if seller == "Белый Ветер":
            parts = urlsplit(url)
            if parts.hostname == "shop.kz" and parts.path.startswith("/offer/"):
                whitewind_matches.setdefault(parts.path, set()).add(sku)
            continue
        yield sku, city, dict(price=Decimal(amount), seller=seller, url=url, checked=checked)
    for row in rows:
        if row["shop"] not in {"whitewind", "arondite", "directshop"}:
            continue
        status, sku, _ = state(row)
        if (status == "pending" and row["shop"] == "whitewind"
                and row.get("match") in {"Нет точного артикула в OVER", "Нет артикула производителя"}):
            path = urlsplit(row["url"]).path
            candidates = whitewind_matches.get(path, set())
            if len(candidates) == 1:
                candidate = next(iter(candidates))
                target = catalog[candidate]
                makers = {brand(item.get("brand")) for item in (row, target)} - {""}
                if len(makers) <= 1 and not any(is_cartridge(item) or is_smartphone(item) for item in (row, target)):
                    status, sku = "auto", candidate
        if status not in {"auto","manual"} or sku not in catalog or is_chip(row) or is_chip(catalog[sku]):
            continue
        for city in city_stock(row, stock):
            if offer := checked_offer(row, city):
                yield sku, city, offer


def best_offers(catalog, rows, state, stock, work):
    best = {}
    for sku, city, offer in regional_offers(catalog, rows, state, stock, work):
        city_offers = best.setdefault(sku, {})
        current = city_offers.get(city)
        if current is None or (offer["price"], current["checked"]) < (current["price"], offer["checked"]):
            city_offers[city] = offer
    return best


def currency(amount):
    digits = f"{amount:,.2f}".replace(",", " ").replace(".", ",")
    return digits.removesuffix(",00") + " ₸"


def display_date(stamp):
    return date.fromisoformat(stamp).strftime("%d.%m.%Y") if stamp else ""


def competitor_price(offer):
    if not offer:
        return '<span class="regional-unavailable">Нет цены в наличии</span>'
    stamp = offer["checked"]
    return (
        f'<a href="{escape(offer["url"], quote=True)}" target="_blank" rel="noopener noreferrer" class="link">'
        f'<strong>{currency(offer["price"])}</strong><span>{escape(offer["seller"])}</span></a>'
        f'<small class="sub">{display_date(stamp)}</small>'
    )


def club_price(observation):
    if not observation:
        return '<span class="regional-unavailable">Нет клубной цены в P1</span>'
    amount, stamp = observation
    return f'<strong>{currency(amount)}</strong><small class="sub">{display_date(stamp)}</small>'


def price_difference(observation, competitor):
    if not observation or competitor is None:
        return ""
    difference = observation[0] - competitor
    if not difference:
        return '<span class="regional-difference">Одинаково · 0 ₸ · 0%</span>'
    favorable = difference < 0
    sign = "−" if favorable else "+"
    percent = abs(difference / competitor * 100)
    formatted = "<0,1" if percent < Decimal("0.05") else f"{percent:.1f}".replace(".", ",")
    label, style = ("OVER дешевле", "better") if favorable else ("OVER дороже", "worse")
    return (f'<span class="regional-difference {style}">{label} · {sign}{currency(abs(difference))}'
            f' · {sign}{escape(formatted)}%</span>')


def parity_price(observation, competitor):
    if not observation or competitor is None or observation[0] <= competitor:
        return ""
    reduction = observation[0] - competitor
    percent = f"{reduction / observation[0]:.1%}".replace(".", ",")
    return (f'<div class="regional-parity"><span>Цена для паритета <strong>{currency(competitor)}</strong></span>'
            f'<small class="sub">Снизить на {currency(reduction)} · {percent} от P1</small></div>')


def kaspi_comparison(quote, observation):
    if quote is None:
        return ""
    if not quote:
        return '<div class="regional-kaspi regional-unavailable">Kaspi · получение сегодня или завтра не найдено</div>'
    net = quote["net"]
    quoted = currency(quote["cash"])
    link = escape(quote["url"], quote=True)
    seller = escape(quote["seller"])
    receipt = {"PICKUP": "Самовывоз", "TO_DOOR": "Доставка", "POSTOMAT": "Постомат", "EXPRESS": "Express"}
    day_label = "сегодня" if quote["receipt_date"] == quote["checked"] else "завтра"
    method = f'{receipt[quote["method"]]} {day_label}'
    if quote["fee"] and quote["method"] != "PICKUP":
        method += f" · доставка {currency(quote['fee'])}"
    checked = datetime.fromisoformat(quote["observed"]).strftime("%d.%m.%Y %H:%M")
    if net is not None:
        result = (f'Бонусная Kaspi <strong>{currency(net)}</strong>'
                  f'<small class="sub">{quoted} − {currency(quote["bonus"])} бонусами Gold</small>')
    else:
        result = f'Kaspi <strong>{quoted}</strong><small class="sub">Бонус Gold не указан</small>'
    return (f'<div class="regional-kaspi">{result}'
            f'<small class="sub"><a href="{link}" class="link" target="_blank" rel="noopener noreferrer">'
            f'{seller}</a> · {method}</small><small class="sub">Проверено {checked}</small>'
            f'{price_difference(observation, net)}</div>')


def cell(sku, city, offer, observation, kaspi):
    competing = offer["price"] if offer else None
    return (
        f'<td data-sku="{escape(sku, quote=True)}" data-city="{city}">'
        '<div class="regional-comparison">'
        '<div><span class="regional-label">Клубная OVER · P1</span>'
        f'<div class="regional-club">{club_price(observation)}</div></div>'
        '<div class="regional-offer"><span class="regional-label">Конкурент</span>'
        f'{competitor_price(offer)}</div></div>'
        f'<div class="regional-gap">{price_difference(observation, competing)}</div>'
        f'{parity_price(observation, competing)}{kaspi_comparison(kaspi, observation)}</td>'
    )


def render_prices(params, catalog, best, club_prices, kaspi_quotes, template):
    query = (params.get("q") or "").strip()
    category = params.get("category") or ""
    needle = norm(query)
    kaspi_mode = params.get("view") == "kaspi"
    kaspi_city = params.get("city") if params.get("city") in CITIES else ""
    if kaspi_mode:
        listed = [sku for sku, matches in kaspi_quotes.items() if not kaspi_city or kaspi_city in matches]
    else:
        listed = catalog if needle else best
    categories = sorted({catalog[s].get("category") or "Без категории" for s in listed}, key=str.casefold)
    matches = []
    for sku in listed:
        item = catalog[sku]
        group = item.get("category") or "Без категории"
        if category and category != group:
            continue
        if needle and needle not in norm(" ".join((sku, item.get("article") or "", item.get("name") or ""))):
            continue
        matches.append((sku, item, group))
    matches.sort(key=lambda item: (item[2].casefold(), norm(item[1].get("name")), item[0]))
    total = len(matches)
    page_count = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(1, int(params.get("page", 1))), page_count)
    start = (page - 1) * PAGE_SIZE
    html_rows = []
    for sku, item, group in matches[start:start + PAGE_SIZE]:
        offers = best.get(sku, {})
        title = escape(item.get("name") or item.get("article") or sku)
        over_url = product_url(item.get("url"))
        if over_url:
            title = f'<a href="{escape(over_url, quote=True)}" class="link" target="_blank" rel="noopener noreferrer">{title}</a>'
        meta = " · ".join(filter(None, (item.get("article"), f"SKU {sku}", group)))
        product = f'<th scope="row"><div>{title}</div><small class="sub">{escape(meta)}</small></th>'
        club = club_prices.get(sku)
        html_rows.append("<tr>" + product + "".join(
            cell(sku, city, offers.get(city), club, kaspi_quotes.get(sku, {}).get(city)) for city in CITIES
        ) + "</tr>")
    if not html_rows:
        html_rows.append('<tr><td colspan="4" class="empty">По этим фильтрам товаров нет.</td></tr>')
    category_options = ['<option value="">Все категории</option>']
    for group in categories:
        selected = " selected" if group == category else ""
        category_options.append(f'<option value="{escape(group, quote=True)}"{selected}>{escape(group)}</option>')
    links = []
    for target, label in ((page - 1, "Назад"), (page + 1, "Дальше")):
        if 1 <= target <= page_count:
            query_params = dict(q=query, category=category, page=target)
            if kaspi_mode:
                query_params["view"] = "kaspi"
            if kaspi_city:
                query_params["city"] = kaspi_city
            link = escape(urlencode(query_params), quote=True)
            links.append(f'<a class="button" href="/prices?{link}">{label}</a>')
    summary = f"{start+1}–{min(start+PAGE_SIZE,total)} из {total:,}".replace(",", " ") if total else "0 товаров"
    filters = {key: val for key, val in (("q", query), ("category", category)) if val}
    kaspi_scope = {"view": "kaspi"}
    market_scope = {}
    if kaspi_city:
        kaspi_scope["city"] = kaspi_city
        market_scope["city"] = kaspi_city
    market_filters = market_scope | filters
    market_url = "/prices" + ("?" + urlencode(market_filters) if market_filters else "")
    kaspi_url = "/prices?" + urlencode(kaspi_scope | filters)
    reset_url = "/prices?" + urlencode(kaspi_scope) if kaspi_mode else "/prices"
    return template.substitute(query=escape(query, quote=True), options="".join(category_options),
                               rows="".join(html_rows), summary=summary, pages="".join(links),
                               mode="kaspi" if kaspi_mode else "", city=kaspi_city,
                               market_url=escape(market_url, quote=True), kaspi_url=escape(kaspi_url, quote=True),
                               reset_url=escape(reset_url, quote=True),
                               market_current="" if kaspi_mode else ' aria-current="page"',
                               kaspi_current=' aria-current="page"' if kaspi_mode else "")
