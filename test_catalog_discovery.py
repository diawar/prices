import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import MagicMock, patch

from catalog_discovery import CatalogDiscovery
from lxml import html
from catalog_parser import CardRemoved, forcecom_urls, parse_arondite, product_urls
from daily_prices import DailyPrices, active_cards, sellable
from price_watch import checked_at


class Pages(dict):
    def __init__(self, host, pages):
        super().__init__(pages)
        self.host = host

    def get(self, url):
        return self[url].encode()


class DiscoveryTests(unittest.TestCase):
    @patch.dict("os.environ", OVER_SPECIAL_FACTOR="1.06", OVER_LOAN_FACTOR="0.90")
    def test_recommendation_rails(self):
        from decimal import Decimal as D
        from recommendations import limits
        def scenario(special, loan, target):
            return limits(D(special) if special else None, D(loan), D(100), D(target), D(130))
        self.assertIsNone(scenario(None, 140, 115)[2])
        self.assertEqual(scenario(104, 140, 115)[:3], (111, 126, 115))
        self.assertEqual(scenario(104, 140, 101)[2], 111)
        self.assertEqual(scenario(104, 140, 128)[2], 126)
        self.assertIsNone(scenario(104, 110, 108)[2])

    def test_dns_schedule_requires_opt_in_and_skips_existing_export(self):
        for enabled, exported, calls in [(False, False, 0), (True, False, 1), (True, True, 0)]:
            with self.subTest(enabled=enabled, exported=exported), tempfile.TemporaryDirectory() as temp:
                work = Path(temp)
                (work/"daily-refresh.json").write_text(json.dumps({"time": "00:00", "dns_catalog": enabled}))
                daily = DailyPrices(work)
                desk = MagicMock()
                desk.rows = {}
                from datetime import datetime
                from regional_prices import AS_OF_ZONE
                today = datetime.now(AS_OF_ZONE).date().isoformat()
                desk.dns_catalog.status.return_value = {"date": today if exported else "", "running": False}
                with patch("daily_prices.Thread.start"), patch("daily_prices.Thread.is_alive", return_value=False):
                    daily.tick(desk)
                    daily.tick(desk)
                self.assertEqual(desk.dns_catalog.run.call_count, calls)

    def test_arondite_visible_offer(self):
        card = """<main><div class="pd-info"><h1>ARONDITE</h1><div class="pd-pn"><b>NMD-37829</b></div>
            <div class="pd-price">668 000 ₸</div><div class="product-stock">{}</div></div></main>"""
        row, = parse_arondite(html.fromstring(card.format("В наличии")))
        self.assertEqual((row["article"],row["price_kzt"]),("NMD-37829","668000"))
        for status in ("Под заказ · 14–20 дней","В наличии · заказ от 5 шт"):
            with self.assertRaises(CardRemoved):
                parse_arondite(html.fromstring(card.format(status)))

    def test_quote_only_without_price_from_similar_goods(self):
        doc = html.fromstring("""<main><div class="pd-info"><h1>Lenovo ThinkStation</h1>
            <div class="pd-pn"><b>THINKSTATION-PGX-1TB</b></div>
            <div class="pd-price">Цена по запросу</div><div class="product-stock">Под заказ</div>
            </div><div class="product-price">120 000 ₸</div></main>""")
        with self.assertRaises(CardRemoved):
            parse_arondite(doc)

    def test_only_confirmed_stock_and_positive_price(self):
        rows = [dict(availability=status,price_kzt=amount) for status, amount in (
            ("В наличии","100"), ("Нет в наличии","100"), ("Под заказ","100"), ("InStock",""),
            ("Предзаказ","100"), ("Не подтверждено","200"), ("В наличии","0"), ("В наличии","-1"))]
        with patch("daily_prices.read_card", return_value=rows):
            self.assertEqual(active_cards(None, None, "directshop", "test"), rows[:1])
        ww = dict(shop="whitewind",url="https://shop.kz/offer/test/",price_kzt="450")
        self.assertFalse(sellable(ww, ({},{})))
        self.assertTrue(sellable(ww, ({("/offer/test/","astana"):(1,"2026")},{})))

    def test_directshop_relative_links_and_duplicate_listing(self):
        root = "https://directshop.kz/"
        client = Pages("directshop.kz", {
            root+"sitemap.xml": "<urlset><url><loc>"+root+"products/a/</loc></url></urlset>",
            root+"all-products": '<a class="product_name" href="products/a"></a>'
                                 '<a href="'+root+'all-products/page-all"></a>',
            root+"all-products/page-all": '<a class="product_name" href="products/b"></a>'
                                          '<a class="product_name" href="https://example.org/products/c"></a>',
        })
        self.assertEqual(list(product_urls(client, "directshop")), [root+"products/a", root+"products/b"])

    def test_forcecom_nested_and_paged(self):
        root = "https://forcecom.kz/catalog/"
        client = Pages("forcecom.kz", {
            root: '<a class="sections-block__item-link" href="/catalog/pc/"></a>',
            root+"pc/": '<a class="sections-list__item-link" href="/catalog/ssd/"></a>',
            root+"ssd/": '<div class="catalog-item"><a href="/catalog/ssd/model/1/"></a></div>'
                         '<a class="arrows-pagination__next" href="?PAGEN_1=2"></a>',
            root+"ssd/?PAGEN_1=2": '<div class="catalog-item"><a href="/catalog/ssd/model/2/"></a></div>',
        })
        self.assertEqual(list(forcecom_urls(client)), [root+"ssd/model/1/", root+"ssd/model/2/"])

    def test_restart_retries_and_repeat_scans(self):
        shop = "directshop"
        with tempfile.TemporaryDirectory() as temp, patch("catalog_discovery.Thread.start"):
            work = Path(temp)
            (work/"daily-refresh.json").write_text(json.dumps({"time": "15:20"}))
            daily = DailyPrices(work)
            service = CatalogDiscovery(daily)
            service.start()
            with closing(service.connect()) as db:
                with db:
                    db.execute("INSERT INTO cards VALUES (?,?,?,?,'')", (shop, "old", checked_at(), "[]"))
                with patch("catalog_discovery.product_urls", return_value=["old", "new", "new"]):
                    service.scan(db, shop)
                    self.assertEqual(db.execute("SELECT url FROM pending_cards").fetchall(), [("new",)])
                    self.assertGreater(service.scan(db, shop), 0)
                with patch("daily_prices.read_card", side_effect=ValueError("temporarily missing")):
                    service.download(db, shop)
                    self.assertEqual(service.download(db, shop), 60)
                with db:
                    db.execute("UPDATE pending_cards SET retry=0")
                    db.execute("UPDATE discovery SET due=0")
            service = CatalogDiscovery(daily)
            service.start()
            with closing(service.connect()) as db:
                with patch("daily_prices.read_card", return_value=[dict(name="Product", availability="InStock",price_kzt="10")]):
                    service.download(db, shop)
                with patch("catalog_discovery.product_urls", return_value=["new", "old"]):
                    service.scan(db, shop)
                self.assertEqual(db.execute("SELECT count(*) FROM cards").fetchone()[0], 2)
                row = next(x for x in service.snapshot() if x["name"] == "Directshop")
                self.assertEqual((row["scanned"], row["pending"], row["added"]), (2, 0, 1))


if __name__ == "__main__":
    unittest.main()
