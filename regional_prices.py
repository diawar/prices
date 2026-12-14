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
    if row["shop"] == "sulpak":
        return ("almaty",)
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


def regional_offers(catalog, rows, state, stock, work, removed_urls=()):
    whitewind_matches = {}
    removed = {(urlsplit(url).netloc.removeprefix("www."), urlsplit(url).path.rstrip("/")) for url in removed_urls}

    for sku, city, checked, article, row in dated_checks(work):
        item = catalog.get(sku)
        if not item or not norm(article) or norm(item.get("article")) != norm(article) or is_chip(item):
            continue
        url = product_url(row.get("source"))
        amount = price(row.get("price"))
        seller = row.get("seller")
        if not (url and amount and seller):
            continue
        address = urlsplit(url)
        if (address.netloc.removeprefix("www."), address.path.rstrip("/")) in removed:
            continue
        if seller == "Белый Ветер":
            parts = urlsplit(url)
            if parts.hostname == "shop.kz" and parts.path.startswith("/offer/"):
                whitewind_matches.setdefault(parts.path, set()).add(sku)
            continue
        yield sku, city, dict(price=Decimal(amount), seller=seller, url=url, checked=checked)
    for row in rows:
        if row["shop"] not in {"whitewind", "arondite", "directshop", "sulpak"}:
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


def currency(amount):
    digits = f"{amount:,.2f}".replace(",", " ").replace(".", ",")
    return digits.removesuffix(",00") + " ₸"


def display_date(stamp):
    return date.fromisoformat(stamp).strftime("%d.%m.%Y") if stamp else ""


def competitor_price(offer):
    amount = offer["price"] if offer["price"] is not None else offer["cash"]
    label = f'<span>{escape(offer["seller"])}</span><strong>{currency(amount)}</strong>'
    if not offer["url"]:
        return label
    return (
        f'<a href="{escape(offer["url"], quote=True)}" target="_blank" rel="noopener noreferrer" class="link">'
        f'{label}</a>'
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


def kaspi_details(quote):
    quoted = currency(quote["cash"])
    merchant = quote["merchant"] if quote["merchant"] != quote["seller"] else ""
    receipt = {"PICKUP": "Самовывоз", "TO_DOOR": "Доставка", "POSTOMAT": "Постомат", "EXPRESS": "Express"}
    day_label = "сегодня" if quote["receipt_date"] == datetime.now(AS_OF_ZONE).date().isoformat() else "завтра"
    method = " · ".join(filter(None, (merchant, f'{receipt[quote["method"]]} {day_label}')))
    if quote["fee"] and quote["method"] != "PICKUP":
        method += f" · доставка {currency(quote['fee'])}"
    checked = datetime.fromisoformat(quote["observed"]).strftime("%d.%m.%Y %H:%M")
    bonus = (f'{quoted} − {currency(quote["bonus"])} бонусами Gold'
             if quote["price"] is not None else "Цена без учёта бонуса · бонус Gold не указан")
    return f'<small class="sub">{bonus}</small><small class="sub">{escape(method)} · {checked}</small>'


def cell(sku, city, offers, observation):
    ordered = sorted(offers, key=lambda offer: (offer["price"] is None, offer["price"] or 0, offer["seller"]))
    listed = []
    for offer in ordered:
        details = (kaspi_details(offer) if "merchant" in offer
                   else f'<small class="sub">{display_date(offer["checked"])}</small>')
        if offer.get("catalog_only"):
            details += '<small class="sub">Цена каталога · наличие не проверено</small>'
        listed.append(f'<li class="regional-offer">{competitor_price(offer)}{details}'
                      f'{price_difference(observation, offer["price"])}</li>')
    comparison = ('<ul class="regional-offers">' + "".join(listed) + '</ul>' if listed
                  else '<span class="regional-unavailable">Нет цены в наличии</span>')
    return (
        f'<td data-sku="{escape(sku, quote=True)}" data-city="{city}">'
        '<span class="regional-label">Клубная OVER · P1</span>'
        f'<div class="regional-club">{club_price(observation)}</div>{comparison}'
        f'{parity_price(observation, ordered[0]["price"] if ordered else None)}</td>'
    )


def render_prices(params, catalog, offers, club_prices, template, kaspi_progress=None, *, special_prices=None):
    query = (params.get("q") or "").strip()
    category = params.get("category") or ""
    seller = params.get("seller") or ""
    needle = norm(query)
    available_sellers = sorted(({name for sellers in offers.values() for name in sellers} | {seller}) - {""},
                               key=str.casefold)
    listed = (catalog if needle and not seller else
              {sku for (sku, _), sellers in offers.items() if not seller or seller in sellers})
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
    special_prices = special_prices or {}
    for sku, item, group in matches[start:start + PAGE_SIZE]:
        title = escape(item.get("name") or item.get("article") or sku)
        over_url = product_url(item.get("url"))
        if over_url:
            title = f'<a href="{escape(over_url, quote=True)}" class="link" target="_blank" rel="noopener noreferrer">{title}</a>'
        meta = " · ".join(filter(None, (item.get("article"), f"SKU {sku}", group)))
        product = f'<th scope="row"><div>{title}</div><small class="sub">{escape(meta)}</small></th>'
        club = club_prices.get(sku)
        special = special_prices.get(sku)
        special_cell = ('<td class="regional-special" data-special>'
                        + (f'<strong>{currency(special[0])}</strong><small class="sub">{display_date(special[1])}</small>'
                           if special else '<span class="regional-unavailable">—</span>') + '</td>')
        html_rows.append("<tr>" + product + special_cell + "".join(
            cell(sku, city, [offer for name, offer in offers.get((sku, city), {}).items()
                            if not seller or name == seller], club) for city in CITIES
        ) + "</tr>")
    if not html_rows:
        html_rows.append('<tr><td colspan="5" class="empty">По этим фильтрам товаров нет.</td></tr>')
    category_options = ['<option value="">Все категории</option>']
    for group in categories:
        selected = " selected" if group == category else ""
        category_options.append(f'<option value="{escape(group, quote=True)}"{selected}>{escape(group)}</option>')
    seller_options = ['<option value="">Все продавцы</option>']
    for name in available_sellers:
        selected = " selected" if name == seller else ""
        seller_options.append(f'<option value="{escape(name, quote=True)}"{selected}>{escape(name)}</option>')
    links = []
    for target, label in ((page - 1, "Назад"), (page + 1, "Дальше")):
        if 1 <= target <= page_count:
            query_params = dict(q=query, category=category, seller=seller, page=target)
            link = escape(urlencode(query_params), quote=True)
            links.append(f'<a class="button" href="/prices?{link}">{label}</a>')
    summary = f"{start+1}–{min(start+PAGE_SIZE,total)} из {total:,}".replace(",", " ") if total else "0 товаров"
    coverage = ""
    if kaspi_progress and kaspi_progress[0]:
        total_cards, checked_cards = kaspi_progress
        parts = [f"{names[0]} {checked_cards.get(city, 0):,} из {total_cards:,}".replace(",", " ")
                 for city, names in CITIES.items()]
        coverage = '<p class="regional-note">Проверено карточек Kaspi сегодня · ' + " · ".join(parts) + '</p>'
    return template.substitute(query=escape(query, quote=True), options="".join(category_options),
                               sellers="".join(seller_options), rows="".join(html_rows),
                               summary=summary, pages="".join(links), kaspi_coverage=coverage)
