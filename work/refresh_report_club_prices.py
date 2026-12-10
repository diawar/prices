"""Refresh the older OVER club prices used in the regional comparison."""

import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

from lxml import etree, html

WORK = Path(__file__).resolve().parent
sys.path.insert(0, str(WORK.parent))

from catalog_parser import clean, klass, price
from over_club_prices import ClubPrices, HOST, REGIONS, product_path, storefront_price, today
from regional_prices import best_offers
from review_server import Desk
from whitewind_stock import CITIES, read_stock


def category_prices(job, *, user_agent):
    city, category, paths, page = job
    region, location = REGIONS[city]
    url = f"https://{HOST}{category}/"
    if page > 1:
        url += "?" + urlencode(dict(PAGEN_2=page))
    headers = {"Cookie": f"current_region={region}; current_location={location}"}
    if user_agent:
        headers["User-Agent"] = user_agent
    request = Request(url, headers=headers)
    with urlopen(request, timeout=15) as response:
        final = urlsplit(response.geturl())
        if final.hostname != HOST or final.path.rstrip("/") != category:
            return {}
        document = html.fromstring(response.read(), parser=html.HTMLParser(encoding="utf-8"))
    chooser = {clean(t) for t in document.xpath(f'//*[{klass("js_city_chooser")}]/span[1]/text()') if clean(t)}
    if chooser != {CITIES[city][0]}:
        return {}
    quotes = {}
    for tile in document.xpath(f'//*[@data-id and {klass("item-parent")}]'):
        href = tile.xpath(f'string((.//a[{klass("thumb")}]/@href)[1])')
        path = product_path(urljoin(url, href))
        if path not in paths or tile.get("data-id") != path.rsplit("/", 1)[-1]:
            continue
        prices = {amount for n in tile.xpath(
            f'.//*[{klass("price_group")}][./*[normalize-space(.)="Клубная цена"]]'
            '//*[@data-currency="KZT"]/@data-value'
        ) if (amount := price(n))}
        if len(prices) == 1:
            unavailable = bool(tile.xpath('.//*[not(*) and normalize-space(.)="Нет в наличии"]'))
            quotes[paths[path]] = (prices.pop(), today(), unavailable)
    return quotes


def refresh():
    desk = Desk(WORK / "ast3-p1.json", WORK / "catalog-review.sqlite", None)
    club_prices = ClubPrices(desk.db, WORK, desk.catalog)
    try:
        default_almaty = "--default-almaty" in sys.argv
        other_cities = "--other-cities" in sys.argv
        user_agent = "" if other_cities else "Mozilla/5.0"
        selected = {"almaty"} if default_almaty else set(CITIES) - {"almaty"} if other_cities else set(CITIES)
        desk.sync()
        stock = read_stock(desk.whitewind_stock.cache)
        offers = best_offers(desk.catalog, desk.rows.values(), desk.state, stock, WORK)
        targets, date_counts = {}, defaultdict(Counter)
        grouped = defaultdict(dict)
        for sku, cities in offers.items():
            url = desk.catalog[sku].get("url")
            path = product_path(url)
            if not path:
                continue
            for city in cities:
                previous = club_prices.lookup(sku, city, url)
                if not previous or not previous[0]:
                    continue
                date_counts[city][previous[1]] += 1
                if previous[1] < today() and city in selected:
                    key = (sku, city, path)
                    targets[key] = previous
                    grouped[city, path.rsplit("/", 1)[0]][path] = key
        print("BEFORE", json.dumps(date_counts), "TARGETS", len(targets), flush=True)
        results, failures = {}, Counter()
        request_lock = Lock()
        next_request = 0

        def attempt(lookup, task):
            nonlocal next_request
            with request_lock:
                sleep(max(0, next_request - monotonic()))
                next_request = monotonic() + (1.25 if other_cities else 0.9)
            try:
                return lookup(task), ""
            except HTTPError as exc:
                return {}, str(exc.code)
            except (OSError, ValueError, etree.LxmlError) as exc:
                return {}, type(exc).__name__

        def work(pool, tasks, lookup):
            for start in range(0, len(tasks), 4):
                batch = tasks[start:start + 4]
                for retry in range(2):
                    quotes, retry_batch = {}, []
                    for task, (observations, error) in zip(batch, pool.map(lambda job: attempt(lookup, job), batch)):
                        quotes.update(observations)
                        if not error:
                            continue
                        failures[error] += 1
                        if error in {"429", "503"}:
                            retry_batch.append(task)
                    with desk.db:
                        desk.db.executemany(
                            "INSERT OR REPLACE INTO over_club_prices VALUES (?, ?, ?, ?, ?, ?)",
                            [(*key, *record) for key, record in quotes.items()],
                        )
                    results.update(quotes)
                    if not retry_batch:
                        break
                    if retry == 0:
                        print("Storefront asked to slow down; retrying after 60 s", flush=True)
                        sleep(60)
                        batch = retry_batch
                    elif len(retry_batch) == len(batch):
                        print("Storefront temporarily unavailable", flush=True)
                        return False
                if start % 20 == 0 or start + 4 >= len(tasks):
                    print(lookup.__name__, min(start + 4, len(tasks)), "/", len(tasks),
                          "saved", len(results), "errors", dict(failures), flush=True)
            return True

        page_numbers = (2, 3) if "--next-pages" in sys.argv else (1,)
        pages = [(city, category, paths, number) for (city, category), paths in grouped.items()
                 if not default_almaty and len(paths) >= 5 for number in page_numbers]
        pages.sort(key=lambda group: -len(group[2]))

        def listing(task):
            return category_prices(task, user_agent=user_agent)

        def card(key):
            _, city, path = key
            quote = storefront_price("https://" + HOST + path + "/", city, storefront_default=default_almaty,
                                     user_agent=user_agent)
            return {key: quote} if quote else {}

        with ThreadPoolExecutor(max_workers=4) as pool:
            if work(pool, pages, listing):
                remaining = sorted((key for key in targets if key not in results),
                                   key=lambda key: (-len(grouped[key[1], key[2].rsplit("/", 1)[0]]), key))
                work(pool, remaining, card)

        for city in CITIES:
            old = sum(key[1] == city for key in targets)
            new = {key: value for key, value in results.items() if key[1] == city}
            changed = sum(bool(v[0]) and Decimal(v[0]) != Decimal(targets[key][0]) for key, v in new.items())
            no_price = sum(not v[0] for v in new.values())
            print("RESULT", city, "checked", len(new), "of", old, "changed", changed,
                  "not_published", no_price, "unconfirmed", old - len(new), flush=True)
    finally:
        club_prices.pool.shutdown()
        desk.db.close()


if __name__ == "__main__":
    refresh()
