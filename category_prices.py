"""Compare prices by OVER category using pairs of prices for the same SKU."""

from collections import defaultdict
from datetime import date
from html import escape
from statistics import median, quantiles
from urllib.parse import urlencode

from article_match import is_chip, norm
from catalog_parser import SHOPS
from regional_prices import checked_offer, city_stock, currency
from whitewind_stock import CITIES


CITY_OPTIONS = {city: names[0] for city, names in CITIES.items()}
ONLINE = "Онлайн · без привязки к городу"
MAX_PRICE_GAP_DAYS = 2


def online_offers(catalog, rows, state, stock):
    for row in rows:
        status, sku, _ = state(row)
        if status not in {"auto", "manual"} or sku not in catalog or is_chip(row) or is_chip(catalog[sku]):
            continue
        if row["shop"] == "whitewind":
            if not city_stock(row, stock):
                continue
        elif norm(row.get("availability")) not in {"в наличии", "instock"}:
            continue
        if offer := checked_offer(row, ""):
            yield sku, offer


def seller_offers(offers):
    by_sku = defaultdict(dict)
    for sku, offer in offers:
        previous = by_sku[sku].get(offer["seller"])
        if previous is None or (offer["checked"], -offer["price"]) > (previous["checked"], -previous["price"]):
            by_sku[sku][offer["seller"]] = offer
    return by_sku


def comparable_dates(left, right):
    return bool(left and right and abs((date.fromisoformat(left) - date.fromisoformat(right)).days)
                <= MAX_PRICE_GAP_DAYS)


def category_samples(catalog, offers, *, club_prices=None, left="", right=""):
    groups = defaultdict(lambda: {"total": 0, "available": 0, "pairs": []})
    for sku, sellers in offers.items():
        item = catalog[sku]
        if club_prices is not None:
            category = item.get("category") or "Без категории"
            groups[category]["total"] += 1
            groups[category]["available"] += bool(sellers)
            saved = club_prices.get(sku)
            if not saved:
                continue
            a = dict(price=saved[0], url="", checked=saved[1])
            eligible = [quote for quote in sellers.values()
                        if quote["price"] is not None and comparable_dates(a["checked"], quote["checked"])]
            if not eligible:
                continue
            b = min(eligible, key=lambda quote: quote["price"])
        else:
            if left not in sellers or right not in sellers or left == right:
                continue
            a, b = sellers[left], sellers[right]
            if not comparable_dates(a["checked"], b["checked"]):
                continue
            category = item.get("category") or "Без категории"
            groups[category]["total"] += 1
        groups[category]["pairs"].append((sku, a, b))
    return groups


def percent_difference(pair):
    _, first, second = pair
    return (first["price"] / second["price"] - 1) * 100


def format_percent(value):
    rounded = round(value, 1)
    return (f"{rounded:+.1f}" if rounded else "0,0").replace(".", ",").replace("-", "−") + "%"


def summary_cells(pairs, show_parity):
    if not pairs:
        columns = 7 if show_parity else 6
        return f'<td class="regional-unavailable" colspan="{columns}">Недостаточно подтверждённых цен</td>'
    percentages = [percent_difference(pair) for pair in pairs]
    money = median(a["price"] - b["price"] for _, a, b in pairs)
    typical = median(percentages)
    direction = "better" if typical < 0 else "worse" if typical > 0 else ""
    band = "—"
    if len(pairs) >= 4:
        q1, _, q3 = quantiles(percentages, n=4, method="inclusive")
        band = f"{format_percent(q1)} … {format_percent(q3)}"
    money_text = ("+" if money > 0 else "−" if money < 0 else "") + currency(abs(money))
    parity = ""
    if show_parity:
        reductions = [(1 - b["price"] / a["price"]) * 100 for _, a, b in pairs if a["price"] > b["price"]]
        text = format_percent(median(reductions)).lstrip("+") if reductions else "—"
        parity = f'<td>{text}</td>'
    return (
        f'<td>{money_text}</td><td><span class="regional-difference {direction}">{format_percent(typical)}</span></td>'
        f'<td>{sum(p < 0 for p in percentages)}</td><td>{percentages.count(0)}</td>'
        f'<td>{sum(p > 0 for p in percentages)}</td><td>{band}</td>{parity}'
    )


def example_links(pairs, catalog, left_name):
    sku, left, right = sorted(pairs, key=percent_difference)[len(pairs) // 2]
    item = catalog[sku]
    article = escape(item.get("article") or sku)
    quotes = []
    for offer, name in ((left, left_name), (right, right["seller"])):
        text = f'{escape(name)} · {currency(offer["price"])}'
        if offer["url"]:
            text = (f'<a href="{escape(offer["url"], quote=True)}" target="_blank"'
                    f' rel="noopener noreferrer" class="link">{text}</a>')
        quotes.append(text)
    return f'<details class="category-example"><summary>Пример · {article}</summary>{"<br>".join(quotes)}</details>'


def select_options(options, selected):
    return "".join(
        f'<option value="{escape(value, quote=True)}"{" selected" if value == selected else ""}>{escape(name)}</option>'
        for value, name in options.items()
    )


def category_scope(params):
    comparing_stores = params.get("view") == "stores"
    scopes = ({"online": ONLINE} if comparing_stores else {}) | CITY_OPTIONS
    scope = params.get("city")
    if scope not in scopes:
        scope = next(iter(scopes))
    return comparing_stores, scope, scopes


def render_categories(params, catalog, offers, template, club_prices):
    comparing_stores, scope, scopes = category_scope(params)
    kaspi_mode = params.get("view") == "kaspi"
    query = (params.get("q") or "").strip()
    sellers = sorted({seller for entries in offers.values() for seller in entries}, key=str.casefold)
    stores = {seller: seller for seller in sellers}
    preferred = ("Arondite", "GreenPrice") if scope == "online" else ("Arondite", "Белый Ветер")
    choices = [seller for seller in preferred if seller in stores] + [seller for seller in sellers if seller not in preferred]
    left = params.get("left")
    if left not in stores:
        left = choices[0] if choices else ""
    right = params.get("right")
    if right not in stores or left == right:
        right = next((seller for seller in choices if seller != left), "")

    if comparing_stores:
        groups = category_samples(catalog, offers, left=left, right=right)
        fields = (
            '<label><span>Сравниваем</span><select name="left">' + select_options(stores, left)
            + '</select></label><label><span>С кем сравниваем</span><select name="right">'
            + select_options(stores, right) + '</select></label>'
        )
        note = f'{left} сравнивается с {right} на одних SKU.' if right else "В выборке пока меньше двух магазинов."
        if scope == "online":
            note += " Используем цены карточек с наличием у продавца. Наличие в конкретном городе отдельно не проверяется."
        left_name = left
        count_heading = "Общие SKU"
    else:
        groups = category_samples(catalog, offers, club_prices=club_prices)
        fields = ""
        note = ("Клубная цена из P1 сравнивается с самым дешёвым предложением в наличии в городе. "
                "«Снижение до паритета» — медианный процент от priceBonus среди SKU, по которым OVER дороже.")
        left_name = "OVER · P1"
        count_heading = "Сравнено / с конкурентом"
        if kaspi_mode:
            note = ("Среди предложений Kaspi с получением сегодня или завтра в выбранном городе берём минимальную цену "
                    "товара и вычитаем бонус этого продавца за Kaspi Gold. "
                    "В медиану входят только пары с подтверждённым бонусом. Стоимость доставки показана отдельно в карточке.")
            count_heading = "Сравнено / доступно / проверено"

    displayed = [(name, sample) for name, sample in groups.items() if norm(query) in norm(name)]
    displayed.sort(key=lambda item: (-len(item[1]["pairs"]), -item[1]["total"], item[0].casefold()))
    rows = []
    for name, group in displayed:
        pairs, total = group["pairs"], group["total"]
        title = escape(name)
        if not comparing_stores:
            raw_query = dict(category=name)
            if kaspi_mode:
                raw_query.update(view="kaspi", city=scope)
            category_query = escape(urlencode(raw_query), quote=True)
            title = f'<a href="/prices?{category_query}" class="link">{title}</a>'
        example = example_links(pairs, catalog, left_name) if pairs else ""
        size = str(len(pairs)) if comparing_stores else f"{len(pairs)} / {total}"
        if kaspi_mode:
            size = f'{len(pairs)} / {group["available"]} / {total}'
        rows.append(f'<tr><th scope="row">{title}{example}</th><td>{size}</td>'
                    f'{summary_cells(pairs, not comparing_stores)}</tr>')
    if not rows:
        columns = 8 if comparing_stores else 9
        rows.append(f'<tr><td colspan="{columns}" class="empty">По этим условиям общих товаров с подтверждёнными ценами нет.</td></tr>')

    total = sum(len(sample["pairs"]) for _, sample in displayed)
    view_urls = {}
    for view in ("market", "stores", "kaspi"):
        filters = {"view": view} if view != "market" else {}
        if query:
            filters["q"] = query
        if params.get("city") in CITY_OPTIONS:
            filters["city"] = scope
        query_string = "?" + urlencode(filters) if filters else ""
        view_urls[f"{view}_url"] = escape("/price-categories" + query_string, quote=True)
    return template.substitute(
        rows="".join(rows), scopes=select_options(scopes, scope), count_heading=count_heading,
        query=escape(query, quote=True), fields=fields, note=escape(note), total=f"{total:,}".replace(",", " "),
        view="kaspi" if kaspi_mode else "stores" if comparing_stores else "market",
        parity_col="" if comparing_stores else '<col class="category-parity">',
        parity_heading="" if comparing_stores else '<th scope="col">Снижение до паритета</th>',
        table_mode="" if comparing_stores else " category-table-parity",
        market_current="" if comparing_stores or kaspi_mode else ' aria-current="page"',
        stores_current=' aria-current="page"' if comparing_stores else "",
        kaspi_current=' aria-current="page"' if kaspi_mode else "",
        kaspi_refresh=('<button type="button" id="kaspiRefresh">Обновить цены Kaspi</button>'
                       '<span id="kaspiRefreshStatus" class="sub" role="status"></span>') if kaspi_mode else "",
        **view_urls,
    )
