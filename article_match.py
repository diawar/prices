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


TITLE_PART = re.compile(r"(?<![\w./#+_-])[a-z0-9]+(?:[./#+_-][a-z0-9]+)*(?![\w./#+_-])")
TITLE_MATCH_SHOPS = {"directshop", "forcecom", "starlinecomp", "sulpak", "greenprice", "whitewind", "arondite"}


def brand(s):
    value = re.sub(r"[\s.\-]", "", norm(s))
    return "hp" if value in {"hewlettpackard", "hpinc"} else value


def same_type(left, right):
    # A code mentioned in an accessory's title can identify the device it fits.
    a, b = norm(left).split(), norm(right).split()
    return bool(a and b and a[0] == b[0] and not re.search(r"\b(для|совместим\w*)\b", norm(right)))


ARTICLE_VARIANT_BRANDS = ("hp", "canon", "legrand")
XIAOMI_BRANDS = {"xiaomi", "redmi", "poco"}
COLOR_NAMES = {
    "black": "black чёрный черный чёрная черная чёрное черное чёрные черные",
    "white": "white белый белая белое белые",
    "gray": "gray grey серый серая серое серые",
    "silver": "silver серебро серебристый серебристая серебристые",
    "blue": "blue синий синяя синее синие",
    "lightblue": "lightblue голубой голубая голубое голубые",
    "green": "green зелёный зеленый зелёная зеленая зелёное зеленое зелёные зеленые",
    "pink": "pink розовый розовая розовое розовые",
    "red": "red красный красная красное красные",
    "purple": "purple фиолетовый фиолетовая фиолетовое фиолетовые",
    "lavender": "lavender лавандовый лавандовая",
    "yellow": "yellow жёлтый желтый жёлтая желтая жёлтое желтое жёлтые желтые",
    "orange": "orange оранжевый оранжевая оранжевое оранжевые",
    "beige": "beige бежевый бежевая бежевое бежевые",
    "brown": "brown коричневый коричневая коричневое коричневые",
    "gold": "gold золотой золотая золотистый золотистая",
    "graphite": "graphite графит графитовый графитовая",
    "transparent": "transparent прозрачный прозрачная прозрачное прозрачные",
    "midnight": "midnight",
    "navy": "navy",
    "ocean": "ocean",
    "sky": "sky",
}
COLOR_BY_WORD = {word: color for color, aliases in COLOR_NAMES.items() for word in aliases.split()}
PHONE_COLOR_BY_WORD = COLOR_BY_WORD | {
    "violet": "violet",
    "cyan": "cyan",
    "teal": "teal",
    "бирюзовый": "teal",
    "бирюзовая": "teal",
}
VARIANT_BRAND_IN_TITLE = re.compile(r"\b(hp|canon|legrand|xiaomi|redmi|poco)\b")
SIZE_IN_INCHES = re.compile(r'(\d+(?:[.,]\d+)?)\s*(?:"|″|дюйм)')
PHONE_TITLE = re.compile(r"^(?:смартфон|smartphone|(?:apple\s+)?iphone)\b")
PHONE_ACCESSORY = re.compile(r"^(?:чехол|бампер|кейс|стекло|пл[её]нка|кабель|зарядн\w*|держатель|case|screen protector)\b")
PHONE_ACCESSORY_CATEGORY = re.compile(r"^(?:аксессуар\w*|чехл\w*|защитн\w*\s+(?:ст[её]кл\w*|пл[её]нк\w*)|кабел\w*|зарядн\w*)\b")
PHONE_ACCESSORY_IN_TITLE = re.compile(r"\b(?:silicone case|clear case|leather case|magsafe case|bumper|screen protector)\b")
PHONE_CAPACITY = re.compile(r"(?<![\w.])(\d+)\s*(gb|гб|tb|тб)\b")
PHONE_COLOR_VARIANTS = re.compile(
    r"\b(?:arc white|aurora purple|black titanium|blush gold|cloud white|cosmic orange|"
    r"crystal blue|deep ocean blue|deep blue|desert titanium|dive blue|dynamic orange|"
    r"glacier|golden black|graphite black|graphite gray|halo blue|inky? black|lake cyan|light gold|"
    r"loden green|midnight black|mist titanium|mocha brown|moonshadow black|natural titanium|"
    r"nebula titanium|night pulse|ocean blue|quiet violet|red blaze|silver dancer|sky blue|"
    r"sky white|soft pink|space black|starlight|starry black|titanium gray|tundra green|"
    r"white titanium|jet black|phantom black|pearl white)\b"
)


def manufacturer(item):
    specified = brand(item.get("brand"))
    if specified:
        return specified
    match = VARIANT_BRAND_IN_TITLE.search(norm(item.get("name")))
    return match[1] if match else ""


def article_variant(article, maker):
    part = code(article)
    if maker == "hp":
        match = re.fullmatch(r"([a-z0-9]{6,9})(?:#([a-z0-9]{3}))?", part)
        if match and distinctive(match[1]) and any(c.isalpha() for c in match[1]):
            return match[1], match[2] or ""
    elif maker == "canon":
        match = re.fullmatch(r"(\d{4}[a-z]\d{3})([a-z]{2})?", part)
        if match:
            return match[1], match[2] or ""
    elif maker == "legrand" and re.fullmatch(r"\d{4,10}", part):
        return part.lstrip("0"), ""
    return "", ""


def colors(item):
    label = norm(item.get("color") or item.get("name"))
    label = re.sub(r"\blight[ -]blue\b", "lightblue", label)
    words = re.findall(r"[^\W\d_]+", label)
    return tuple(dict.fromkeys(COLOR_BY_WORD[word] for word in words if word in COLOR_BY_WORD))


def inch_sizes(item):
    return {n.replace(",", ".") for n in SIZE_IN_INCHES.findall(norm(item.get("name")))}


def is_phone_accessory(item):
    title = norm(item.get("name"))
    return bool(PHONE_ACCESSORY.match(title) or PHONE_ACCESSORY_IN_TITLE.search(title)
                or PHONE_ACCESSORY_CATEGORY.match(norm(item.get("category"))))


def is_smartphone(item):
    if is_phone_accessory(item):
        return False
    title = norm(item.get("name"))
    category = norm(item.get("category"))
    return bool(PHONE_TITLE.match(title) or category in {"смартфоны", "smartphones", "смартфоны и мобильные телефоны"})


def phone_storage(item):
    return max((int(amount) * (1024 if unit in {"tb", "тб"} else 1)
                for amount, unit in PHONE_CAPACITY.findall(norm(item.get("name")))), default=0)


def color_words(label, explicit=False):
    if not re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+){0,3}", label):
        return ""
    words = re.findall(r"[^\W\d_]+", label)
    if not explicit and not any(word in PHONE_COLOR_BY_WORD for word in words):
        return ""
    return " ".join(PHONE_COLOR_BY_WORD.get(word, word) for word in words)


def smartphone_color(item):
    explicit = norm(item.get("color"))
    label = explicit or norm(item.get("name"))
    label = re.sub(r"\bgrey\b", "gray", label)
    label = re.sub(r"\blight[ -]blue\b", "lightblue", label)
    label = re.sub(r"\bкосмическ\w*\s+оранжев\w*\b", "cosmic orange", label)
    label = re.sub(r"\bкосмическ\w*\s+ч[её]рн\w*\b", "space black", label)
    shades = set(PHONE_COLOR_VARIANTS.findall(label))
    if shades:
        return next(iter(shades)) if len(shades) == 1 else ""

    # The marketed shade often follows the storage capacity. Keep an unfamiliar
    # modifier when the title clearly presents it as part of the color name.
    capacities = list(PHONE_CAPACITY.finditer(label))
    if explicit:
        return color_words(label, explicit=True)
    if capacities:
        tail = label[capacities[-1].end():].strip(" -")
        tail = re.sub(r"^(?:5g|rom|storage|пзу)\b[\s:-]*", "", tail)
        alternate = {c for part in re.findall(r"\(([^)]+)\)", tail) if (c := color_words(part.strip()))}
        if alternate:
            return next(iter(alternate)) if len(alternate) == 1 else ""
        color_label = re.split(r"[,;|()]", tail, maxsplit=1)[0].strip(" -")
        if captured := color_words(color_label):
            return captured
    basic = {PHONE_COLOR_BY_WORD[word] for word in re.findall(r"[^\W\d_]+", label) if word in PHONE_COLOR_BY_WORD}
    return next(iter(basic)) if len(basic) == 1 else ""


BOARD_TITLE = re.compile(r"^(?:мат(?:еринская|\.)\s*плата|системная плата|motherboard|mainboard)\s+")
BOARD_MAKER = re.compile(r"^(asrock|asus|biostar|colorful|gigabyte|max[ -]?sun|msi|supermicro)\b")
BOARD_REVISION = re.compile(r"\brev[.\s]*(\d+(?:\.\d+)?)\b")
BOARD_PART_NUMBER = re.compile(r"(?:90mb[\da-z-]+|90-mx[\da-z-]+|911-[\da-z-]+|9m[\da-z]+-[\da-z-]+)")


def is_motherboard(item):
    return norm(item.get("category")) == "материнские платы" or bool(BOARD_TITLE.match(norm(item.get("name"))))


def is_board_shop_code(item):
    article = norm(item.get("article"))
    return (item.get("shop") == "directshop" and article.isdecimal()
            and article == norm(item.get("shop_sku")) and is_motherboard(item))


def motherboard_model(item):
    title = BOARD_TITLE.sub("", norm(item.get("name")))
    maker = brand(item.get("brand"))
    if title_brand := BOARD_MAKER.match(title):
        actual = brand(title_brand[1])
        if maker and maker != actual:
            return "", ""
        maker, title = actual, title[title_brand.end():].strip()
    if not maker:
        return "", ""
    model, *specs = re.split(r"[,\[]", title, maxsplit=1)
    model = re.sub(r"\s+mb\s*$", "", model.strip()) if "[" in title else model.strip()
    if item.get("shop") == "greenprice":
        model = re.sub(r"\s+ч[её]рн(?:ый|ая|ое)$", "", model)
    part = norm(item.get("article"))
    if BOARD_PART_NUMBER.fullmatch(part):
        model = re.sub(r"\s+\(" + re.escape(part) + r"\)$", "", model)
    revision = BOARD_REVISION.search(model)
    alternate_revision = BOARD_REVISION.search(" ".join([*specs, part]))
    if alternate_revision:
        version = alternate_revision[1].removesuffix(".0")
        if revision and revision[1].removesuffix(".0") != version:
            return "", ""
        if not revision:
            model += " " + alternate_revision[0]
    if maker == "gigabyte":
        model = re.sub(r"^ga-", "", model)
    model = re.sub(r"\bddr\s*([345])\b", r"d\1", model)
    model = BOARD_REVISION.sub(lambda match: "rev" + match[1].removesuffix(".0"), model)
    # Links use the whole model. Retain qualifiers, decimals, slashes and plus signs.
    model = re.sub(r"[\s()\-]", "", model)
    return maker, model if distinctive(model) else ""


CHIP_TITLE = re.compile(
    r"^(?:(?:набор|комплект|совместим\w*|универсальн\w*|одноразов\w*|сменн\w*|replacement)\s+)*"
    r"(?:(?:микро)?чип(?:ы|ов)?|chips?)\b"
)
CARTRIDGE_TITLE = re.compile(
    r"^(?:(?:лазерн\w*|струйн\w*|совместим\w*|оригинальн\w*|восстановлен\w*|драм|drum|toner|ink)[ -]+)*"
    r"(?:картридж\w*|тонер\w*|cartridge\w*|toner)\b"
)
CARTRIDGE_CATEGORY = re.compile(r"^(?:картридж\w*|тонер\w*|матричные картридж\w*)\b")
UNSPECIFIED_MAKERS = {"", "безбренда", "безпроизводителя", "нетбренда", "неуказан", "неуказано",
                      "неизвестно", "unknown", "none", "n/a", "unbranded", "noname", "oem"}
PRINTER_MAKERS = {"hp", "canon", "xerox", "epson", "brother", "samsung", "ricoh", "kyocera", "pantum", "lexmark", "oki"}
PRINTER_BRAND_IN_TITLE = re.compile(r"\b(?:" + "|".join(sorted(PRINTER_MAKERS)) + r")\b")
ALTERNATIVE_CARTRIDGE = re.compile(
    r"\b(?:совместим\w*\s+(?:картридж|тонер)|(?:картридж|тонер)\s+совместим\w*|"
    r"compatible\s+(?:cartridge|toner)|euro[ -]?print|colorfix|net[ -]?product|"
    r"hi[ -]?black|nv[ -]?print|static control|sakura|cactus|g\s*&\s*g)\b"
)


def is_chip(item):
    return bool(CHIP_TITLE.match(norm(item.get("name")).lstrip('«"'))
                or re.match(r"^(?:чипы|chips)\b", norm(item.get("category"))))


def is_cartridge(item):
    return not is_chip(item) and bool(CARTRIDGE_TITLE.match(norm(item.get("name")))
                                     or CARTRIDGE_CATEGORY.match(norm(item.get("category"))))


def cartridge_maker(item):
    maker = brand(item.get("brand"))
    if maker in UNSPECIFIED_MAKERS:
        return ""
    if maker in PRINTER_MAKERS:
        title = norm(item.get("name"))
        head, *compatibility = re.split(r"\b(?:для|for)\b", title, maxsplit=1)
        marker = rf"\b{maker}\b"
        stated = set(PRINTER_BRAND_IN_TITLE.findall(head))
        if (stated and maker not in stated) or ALTERNATIVE_CARTRIDGE.search(head) or (
                CARTRIDGE_TITLE.match(title) and compatibility and not re.search(marker, head)
                and re.search(marker, compatibility[0])):
            return ""
    return maker


class ArticleIndex:
    def __init__(self, catalog):
        self.catalog = catalog
        self.literal = defaultdict(set)
        self.parts = defaultdict(set)
        self.titles = defaultdict(set)
        self.variants = defaultdict(dict)
        self.boards = defaultdict(set)
        for sku, item in catalog.items():
            part = norm(item.get("article"))
            if part:
                self.literal[part].add(sku)
                self.parts[code(part)].add(sku)
            for token in re.findall(r"[\w]+(?:[./#+_-][\w]+)*", norm(item.get("name"))):
                key = code(token)
                if distinctive(key):
                    self.titles[key].add(sku)
            maker = manufacturer(item)
            base, suffix = article_variant(part, maker)
            if base:
                self.variants[maker, base][sku] = suffix
            if is_motherboard(item):
                board_brand, model = motherboard_model(item)
                if model:
                    self.boards[board_brand, model].add(sku)

    def lookup(self, article):
        literal = self.literal.get(norm(article), set())
        key = code(article)
        if not distinctive(key):
            return literal, set()
        return literal | self.parts.get(key, set()), self.titles.get(key, set())

    def variant_candidates(self, article, row):
        maker = manufacturer(row)
        brands = (maker,) if maker else ARTICLE_VARIANT_BRANDS
        hits = set()
        for name in brands:
            base, _ = article_variant(article, name)
            hits.update(self.variants.get((name, base), ()))
        return hits

    def review(self, reason, candidates):
        return dict(match=reason, candidate_skus=", ".join(sorted(candidates)))

    def compare_cartridge(self, row, candidates):
        maker = cartridge_maker(row)
        if not maker:
            return self.review("Производитель картриджа у продавца не подтверждён", candidates)
        literal = self.literal.get(norm(row.get("article")), set())
        exact = candidates & literal
        if not exact:
            return self.review("Нет полного артикула картриджа в OVER", candidates)
        makers = {sku: cartridge_maker(self.catalog[sku]) for sku in exact}
        confirmed = {sku for sku, value in makers.items() if value == maker}
        if len(confirmed) != 1:
            reason = "Несколько картриджей одного производителя" if confirmed else "Производитель картриджа не совпал или не указан"
            return self.review(reason, confirmed or exact)
        sku = next(iter(confirmed))
        return dict(match="Точный артикул и производитель картриджа", over_sku=sku,
                    over_url=self.catalog[sku].get("url", ""))

    def compare_motherboard(self, row, fields):
        maker, model = motherboard_model(row)
        candidates = self.boards.get((maker, model), set())
        if not candidates:
            return None
        if len(candidates) > 1:
            if len(candidates & fields) == 1:
                return None
            return self.review("Несколько SKU одной модели материнской платы", candidates)
        sku = next(iter(candidates))
        if sku in fields:
            return None
        conflicts = {s for s in fields if is_motherboard(self.catalog[s])
                     and brand(self.catalog[s].get("brand")) == maker}
        seller_part, over_part = norm(row.get("article")), norm(self.catalog[sku].get("article"))
        different_parts = (BOARD_PART_NUMBER.fullmatch(seller_part) and BOARD_PART_NUMBER.fullmatch(over_part)
                           and code(seller_part) != code(over_part))
        if conflicts or different_parts:
            return self.review("Модель совпадает, проверьте артикул материнской платы", conflicts | {sku})
        return dict(match="Точная модель и бренд материнской платы", over_sku=sku,
                    over_url=self.catalog[sku].get("url", ""))

    def smartphone_candidates(self, row, plausible):
        if is_phone_accessory(row):
            return self.review("Смартфон и аксессуар требуют сверки", plausible)
        seller_color = smartphone_color(row)
        if not seller_color:
            return self.review("Цвет смартфона у продавца не подтверждён", plausible)
        phones = {s: self.catalog[s] for s in plausible if is_smartphone(self.catalog[s])}
        seller_storage = phone_storage(row)
        if not phones:
            return self.review("Смартфон и тип товара OVER требуют сверки", plausible)
        over_colors = {s: smartphone_color(item) for s, item in phones.items()}
        if not all(over_colors.values()):
            return self.review("Цвет смартфона OVER не подтверждён", plausible)
        color_matches = [s for s in phones if over_colors[s] == seller_color]
        if not color_matches:
            return self.review("Цвета смартфона различаются", plausible)
        storages = {s: phone_storage(item) for s, item in phones.items()}
        if not seller_storage and len(set(storages.values()) - {0}) > 1:
            return self.review("Уточните память смартфона", color_matches)
        matches = [s for s in color_matches if not (seller_storage and storages[s])
                   or seller_storage == storages[s]]
        if len(matches) != 1:
            return self.review("Уточните версию смартфона", color_matches)
        return matches

    def compare(self, row):
        result = self.compare_article(row)
        if result.get("match") not in {"Нет артикула производителя", "Нет точного артикула в OVER"}:
            return result
        article = norm(row.get("article"))
        if (row.get("shop") not in TITLE_MATCH_SHOPS or not brand(row.get("brand"))
                or (article and (not article.isdecimal() or article != norm(row.get("shop_sku"))))
                or is_cartridge(row) or is_chip(row)):
            return result
        return self.compare_title_part(row) or result

    def compare_title_part(self, row):
        maker = brand(row.get("brand"))
        title = re.split(r"\b(?:для|совместим\w*|for)\b", norm(row.get("name")), maxsplit=1)[0]
        matches = {}
        parts = set(TITLE_PART.findall(title))
        # A model in parentheses or square brackets can include spaces.
        parts.update(norm(v) for v in re.findall(r"[\[(]([^()\[\]]{5,48})[\])]", title))
        for part in parts:
            if not distinctive(code(part)):
                continue
            for sku in self.literal.get(part, ()) or self.parts.get(code(part), ()):
                item = self.catalog[sku]
                if brand(item.get("brand")) != maker or is_chip(item) or is_cartridge(item):
                    continue
                if part not in self.literal and not same_type(title,item.get("name")):
                    continue
                match = self.compare_article(dict(row, article=item.get("article")))
                if match.get("over_sku") == sku:
                    matches[sku] = match
        if len(matches) == 1:
            return dict(next(iter(matches.values())), match="Полный артикул в названии и бренд")
        if matches:
            return self.review("В названии найдено несколько артикулов OVER", matches)
        return None

    def compare_article(self, row):
        article = "" if is_board_shop_code(row) else row.get("article") or ""
        fields, titles = self.lookup(article)
        if is_chip(row):
            return self.review("Отдельный чип требует ручной сверки", fields or titles)
        if is_motherboard(row):
            result = self.compare_motherboard(row, fields)
            if result:
                return result
        if not norm(article):
            return {"match": "Нет артикула производителя"}
        maker = manufacturer(row)
        base, suffix = article_variant(article, maker)
        variants = self.variants.get((maker, base), {})
        if variants:
            exact_suffix = {sku for sku, value in variants.items() if suffix and value == suffix}
            if suffix and not exact_suffix and any(variants.values()):
                return self.review("Разные суффиксы артикула", variants)
            fields = exact_suffix or set(variants)
        pool = fields or titles
        if not pool:
            return {"match": "Нет точного артикула в OVER"}
        products = {sku for sku in pool if not is_chip(self.catalog[sku])}
        if not products:
            return self.review("В OVER найден отдельный чип", pool)
        if is_cartridge(row) or any(is_cartridge(self.catalog[sku]) for sku in products):
            return self.compare_cartridge(row, products)
        pool = products
        fields = fields & products
        specified_brand = brand(row.get("brand"))
        # Unknown brands cannot safely disambiguate two otherwise identical codes.
        plausible = [s for s in pool if not specified_brand or not brand(self.catalog[s].get("brand"))
                     or specified_brand == brand(self.catalog[s].get("brand"))]
        phone_match = plausible and (is_smartphone(row)
                                     or any(is_smartphone(self.catalog[s]) for s in plausible))
        if phone_match:
            checked = self.smartphone_candidates(row, plausible)
            if isinstance(checked, dict):
                return checked
            plausible = checked
        elif plausible and (maker in XIAOMI_BRANDS or
                            any(manufacturer(self.catalog[s]) in XIAOMI_BRANDS for s in plausible)):
            seller_colors = colors(row)
            over_colors = {s: colors(self.catalog[s]) for s in plausible}
            if seller_colors or any(over_colors.values()):
                seller_sizes = inch_sizes(row)
                matches = [s for s in plausible if seller_colors and over_colors[s] == seller_colors
                           and (not seller_sizes or not inch_sizes(self.catalog[s])
                                or bool(seller_sizes & inch_sizes(self.catalog[s])))]
                if len(matches) != 1 or any(not color for color in over_colors.values()):
                    reason = "Проверьте цвет или размер Xiaomi"
                    return self.review(reason, plausible)
                if len(plausible) > 1 and not seller_sizes and len({frozenset(inch_sizes(self.catalog[s]))
                                                                   for s in plausible}) > 1:
                    return self.review("Проверьте размер Xiaomi", plausible)
                plausible = matches
        if len(plausible) == 1:
            sku = plausible[0]
            item = self.catalog[sku]
            same_brand = bool(specified_brand and specified_brand == brand(item.get("brand")))
            if variants:
                precise = norm(article) == norm(item.get("article"))
                reason = "Точный артикул и бренд" if precise else "Артикул с учётом записи производителя"
                return dict(match=reason, over_sku=sku, over_url=item.get("url",""))
            if fields and (same_brand or distinctive(code(article))):
                precise = norm(article) == norm(item.get("article"))
                if phone_match:
                    reason = "Артикул и цвет смартфона"
                else:
                    reason = "Точный артикул и бренд" if precise and same_brand else "Единственный полный артикул"
                return dict(match=reason, over_sku=sku, over_url=item.get("url",""))
            if not fields and same_brand and same_type(row.get("name"),item.get("name")):
                return dict(match="Артикул в названии OVER и бренд", over_sku=sku, over_url=item.get("url",""))
        return self.review("Требует сверки", plausible or pool)
