"""Read the OVER special price shown in the P1 master catalog."""

import json
import os
import runpy
from datetime import date, datetime
from decimal import Decimal
from time import sleep
from urllib.error import HTTPError

from catalog_parser import price
from p1_client import fetch_pricing_page
from p1_club_prices import SNAPSHOT, write_price_snapshot
from regional_prices import AS_OF_ZONE


SPECIAL_SNAPSHOT = "over-p1-special-prices.json"
BATCH_SIZE = 100


class SpecialPriceUnavailable(ValueError):
    pass


def load_special_prices(work):
    result = {}
    for name, field in ((SPECIAL_SNAPSHOT, "prices"), (SNAPSHOT, "special_prices")):
        source = work / name
        if source.is_file():
            data = json.loads(source.read_text(encoding="utf-8"))
            checked = date.fromisoformat(data["checked"]).isoformat()
            for sku, value in data.get(field, {}).items():
                if sku not in result or checked >= result[sku][1]:
                    result[sku] = Decimal(value), checked
    return result


def special_values(page, requested):
    rows = page.get("rows")
    committed = page.get("committed")
    if not isinstance(rows, list) or not isinstance(committed, dict) or not committed.keys() <= requested:
        raise SpecialPriceUnavailable("P1 вернул неожиданный формат спеццен.")
    seen = set()
    prices = {}
    for row in rows:
        sku = row.get("sku") if isinstance(row, dict) else None
        if not isinstance(sku, str) or sku not in requested or sku in seen:
            raise SpecialPriceUnavailable("Ответ спеццен P1 содержит неожиданный или повторный SKU.")
        seen.add(sku)
        current = row.get("currentValues") or {}
        if not isinstance(current, dict):
            raise SpecialPriceUnavailable("P1 вернул неожиданный формат спеццены по SKU.")
        # Built-in types display the current value when the base catalog omits it.
        # A committed calculation can differ from the value shown in the table.
        value = current.get("SPECIAL")
        if type(value) in (int, Decimal) and (amount := price(value)):
            prices[sku] = amount
    return prices


def refresh_special_prices(work, catalog, integration=None):
    primary = work / SNAPSHOT
    data = json.loads(primary.read_text(encoding="utf-8")) if primary.is_file() else {}
    known = set(catalog) | set(data.get("kaspi_cards", {}))
    if not known:
        raise SpecialPriceUnavailable("В Over Club Price пока нет SKU для загрузки спеццен.")
    checked = datetime.now(AS_OF_ZONE).date().isoformat()
    raw = data.get("special_prices", {}) if data.get("checked") == checked else {}
    found = {sku: value for sku, value in raw.items() if sku in known}
    pending = sorted(known - found.keys())
    if pending:
        token = os.environ.get("P1_PRICING_API_TOKEN") or os.environ.get("P1_API_TOKEN")
        source = os.environ.get("OVER_P1_INTEGRATION") or integration
        if not token and source:
            token = runpy.run_path(str(source)).get("token")
        if not token:
            raise SpecialPriceUnavailable("Укажите ключ чтения спеццен в P1_PRICING_API_TOKEN.")
        for offset in range(0, len(pending), BATCH_SIZE):
            batch = pending[offset:offset+BATCH_SIZE]
            try:
                page = fetch_pricing_page(batch, token)
            except HTTPError as error:
                if error.code in (401, 403):
                    raise SpecialPriceUnavailable(
                        f"P1 не разрешил чтение спеццен (HTTP {error.code}). Нужен доступ к запросу Мастер каталога."
                    ) from None
                raise
            found.update(special_values(page, set(batch)))
            if offset+BATCH_SIZE < len(pending):
                sleep(0.6)
    write_price_snapshot(work / SPECIAL_SNAPSHOT, {"checked": checked, "prices": found})
    return len(found), len(known)
