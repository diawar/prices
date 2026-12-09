"""Shared part-number lookup for the parser and the review desk."""
import re
import unicodedata
from collections import defaultdict


def norm(s):
    text = unicodedata.normalize("NFKC", str(s or "")).casefold()
    return " ".join(re.sub("[‐‑‒–—−]", "-", text).split())


def code(s):
    return re.sub(r"[\s./_\-]", "", norm(s))


def distinctive(s):
    return len(s) >= 5 and any(c.isdigit() for c in s) and (any(c.isalpha() for c in s) or len(s) >= 8)


def brand(s):
    return re.sub(r"[\s.\-]", "", norm(s))


def same_type(left, right):
    # A code mentioned in an accessory's title can identify the device it fits.
    a, b = norm(left).split(), norm(right).split()
    return bool(a and b and a[0] == b[0] and not re.search(r"\b(для|совместим\w*)\b", norm(right)))


class ArticleIndex:
    def __init__(self, catalog):
        self.catalog = catalog
        self.literal = defaultdict(set)
        self.parts = defaultdict(set)
        self.titles = defaultdict(set)
        for sku, item in catalog.items():
            part = norm(item.get("article"))
            if part:
                self.literal[part].add(sku)
                self.parts[code(part)].add(sku)
            for token in re.findall(r"[\w]+(?:[./#+_-][\w]+)*", norm(item.get("name"))):
                key = code(token)
                if distinctive(key):
                    self.titles[key].add(sku)

    def lookup(self, article):
        literal = self.literal.get(norm(article), set())
        key = code(article)
        if not distinctive(key):
            return literal, set()
        return literal | self.parts.get(key, set()), self.titles.get(key, set())

    def compare(self, row):
        article = row.get("article") or ""
        if not norm(article):
            return {"match": "Нет артикула производителя"}
        fields, titles = self.lookup(article)
        pool = fields or titles
        if not pool:
            return {"match": "Нет точного артикула в OVER"}
        maker = brand(row.get("brand"))
        # Unknown brands cannot safely disambiguate two otherwise identical codes.
        plausible = [s for s in pool if not maker or not brand(self.catalog[s].get("brand"))
                     or maker == brand(self.catalog[s].get("brand"))]
        if len(plausible) == 1:
            sku = plausible[0]
            item = self.catalog[sku]
            same_brand = bool(maker and maker == brand(item.get("brand")))
            if fields and (same_brand or distinctive(code(article))):
                precise = norm(article) == norm(item.get("article"))
                reason = "Точный артикул и бренд" if precise and same_brand else "Единственный полный артикул"
                return dict(match=reason, over_sku=sku, over_url=item.get("url",""))
            if not fields and same_brand and same_type(row.get("name"),item.get("name")):
                return dict(match="Артикул в названии OVER и бренд", over_sku=sku, over_url=item.get("url",""))
        return dict(match="Требует сверки", candidate_skus=", ".join(sorted(plausible or pool)))
