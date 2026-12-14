"""Read-only access to the P1 catalog using the application's own credential."""

import json
import os
from decimal import Decimal
from urllib.request import HTTPRedirectHandler, Request, build_opener


ENDPOINT = "https://p1.overclockers.kz/api/master-catalog/all"
SPECIAL_ENDPOINT = "https://p1.overclockers.kz/api/pricing-workbench/display/page"
MAX_RESPONSE_BYTES = 64 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def post_p1(endpoint, payload, token):
    token = token.strip()
    if not token or any(ord(char) < 33 or ord(char) > 126 for char in token):
        raise ValueError("Укажите действующий ключ API P1.")
    body = json.dumps(payload).encode("utf-8")
    request = Request(endpoint, data=body, headers={"Authorization": "Bearer " + token,
                      "Content-Type": "application/json", "Accept": "application/json"})
    with build_opener(NoRedirect()).open(request, timeout=30) as response:
        data = response.read(MAX_RESPONSE_BYTES + 1)
    if len(data) > MAX_RESPONSE_BYTES:
        raise ValueError("Ответ P1 слишком большой.")
    result = json.loads(data, parse_float=Decimal)
    if not isinstance(result, dict):
        raise ValueError("P1 вернул неожиданный формат ответа.")
    return result


def p1_fetch(token=None):
    token = os.environ.get("P1_API_TOKEN", "") if token is None else token

    def fetch(page, size):
        result = post_p1(ENDPOINT, {"pageSize": size, "pageNumber": page, "filterModels": [],
                                   "sort": {"active": "skuOver", "direction": "asc"}}, token)
        if not isinstance(result.get("pageItems"), list):
            raise ValueError("P1 вернул неожиданный формат каталога.")
        return result

    return fetch


def fetch_pricing_page(skus, token):
    if not 1 <= len(skus) <= 100:
        raise ValueError("Запрос спеццен P1 принимает от 1 до 100 SKU.")
    return post_p1(SPECIAL_ENDPOINT, {"skus": skus}, token)
