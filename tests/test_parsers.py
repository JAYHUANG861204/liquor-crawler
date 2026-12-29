"""離線測試：用假資料檢查各解析函式。執行：python -m pytest tests 或 python tests/test_parsers.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from crawler.common import parse_volume, parse_abv, to_num, split_prices
from crawler import brands
from crawler.sites import my9, ninecity, changi, s609
from crawler.browser import prices_in, stock_in, text_lines

def test_common():
    assert parse_volume("Blue Label 1000ML 40%") == 1000
    assert parse_volume("Gin 1L") == 1000
    assert parse_volume("70cl") == 700
    assert parse_volume("布坎南12年1000ml") == 1000
    assert parse_abv("Blue Label 1000ML 40%") == 40
    assert parse_abv("酒精濃度：56.3%") == 56.3
    assert parse_abv("15% off") is None or parse_abv("15% off") == 15
    assert to_num("$ 1,480") == 1480
    assert split_prices([276.6, 249.0]) == (276.6, 249.0)

def test_brands():
    assert brands.normalize("Kongsgaard 康士嘉酒莊") == "Kongsgaard"
    assert brands.normalize(None, "格蘭傑 Glenmorangie 13年 雪莉桶") == "Glenmorangie"
    assert brands.normalize(None, "布坎南DELUXE-12年調和威士忌1000ml") == "Buchanan's"
    assert brands.normalize("NIKKA 一甲") == "Nikka"
    # 之前出過錯的案例，避免再犯
    cases = {
        (None, "諾蒂絲琴酒700ml"): "諾蒂絲", (None, "南非圖卡納白稍南白葡萄酒750ml"): "圖卡納",
        (None, "布納哈本1998年蘋果白蘭地桶"): "Bunnahabhain", (None, "古董玩家Antiquary12年調和威士忌700ml"): "Antiquary",
        (None, "吉拉15年雪莉RESERVE單一純麥威士忌700ml"): "Jura", (None, "Nikka Frontier90週年紀念調和威士忌500"): "Nikka",
        (None, "AS WE GET IT高地雪莉桶單一純麥威士忌700ml"): "As We Get It", (None, "梅酒王720ml"): "梅酒王",
        (None, "國盛知多梅酒"): "Kunizakari", (None, "大山夢工房柑橘梅酒720ml"): "大山夢工房",
        ("23RD STREET DISTILLERY", ""): "23rd Street Distillery", ("WARWICK", ""): "Warwick", ("JD&S", ""): "JD&S",
        ("The Glen Grant", ""): "Glen Grant", ("Ch. Lafite Rothschild", ""): "Château Lafite Rothschild",
        ("中野BC", "中野BC 綠茶梅酒"): "Nakano BC", (None, "天文台 The Observatory 20年 單一穀物"): "The Observatory",
        (None, "卡賽瑞 Marqués de Cáceres 西班牙 粉紅葡萄酒"): "Marqués de Cáceres", (None, "威斯德 Westward 單一麥芽"): "Westward",
        (None, "極 CRAFT 蒔香琴酒"): "極", (None, "10 Years Old Tawny Port 道斯10年陳年波特(盒裝)"): "Dow's",
        (None, "Gran Reserva Cabernet Sauvignon 銀面具特選卡本內蘇維翁 2019"): "銀面具",
        (None, "Léoville Las-Cases 拉斯卡斯堡 2018"): "Léoville Las-Cases", ("1792", ""): "1792", (None, "野格 迷你酒 / Jägermeister Mini Size"): "Jägermeister",
    }
    for (b, n), want in cases.items():
        assert brands.normalize(b, n) == want, (b, n, brands.normalize(b, n), want)

def test_my9():
    p = my9.parse_product({"title": "康士嘉酒莊 國王的農場 || Kongsgaard King's Farm 2024", "vendor": "Kongsgaard 康士嘉酒莊",
        "handle": "abc", "body_html": "<p>酒精濃度 14.5%</p>", "images": [{"src": "https://x/i.png"}],
        "variants": [{"price": "3800.00", "compare_at_price": "4300.00", "available": True, "option1": "750ml"}]})
    assert (p.brand, p.volume_ml, p.abv, p.list_price, p.promo_price, p.stock) == ("Kongsgaard", 750, 14.5, 4300, 3800, "有貨")

NINE = """<html><head><meta property="og:title" content="格蘭傑 Glenmorangie 13年 雪莉桶 台灣限定版｜洋酒城">
<meta property="og:image" content="//fs1.shop123.com.tw/a.jpg"><meta property="og:url" content="https://www.9city.com.tw/product/P260720011860"></head>
<body><h1>格蘭傑 Glenmorangie 13年 雪莉桶 台灣限定版</h1><h6>Glenmorangie 13YO Sherry Cask</h6>
<table><tr><th>產地</th><th>類別</th><th>酒精濃度</th><th>包裝</th></tr><tr><td>蘇格蘭</td><td>單一麥芽</td><td>40%</td><td>盒裝</td></tr></table>
<div>建議售價</div><div>$ 1,480</div><div>會員特價</div><div>$ 1,268 ( 700ml )</div><div>容量規格</div><div>700ml</div>
<button>加入購物車</button><a href="/product/P1?promotion_product_sn=363">x</a><a href="category.php?type=1&arem=67&arem1=660">c</a></body></html>"""

def test_9city():
    p = ninecity.parse_product(NINE, "https://www.9city.com.tw/product/P260720011860")
    assert (p.brand, p.volume_ml, p.abv, p.list_price, p.promo_price, p.stock) == ("Glenmorangie", 700, 40, 1480, 1268, "可訂購")
    assert p.image == "https://fs1.shop123.com.tw/a.jpg"
    prods, cats = ninecity._links(NINE, "https://www.9city.com.tw/")
    assert prods == {"https://www.9city.com.tw/product/P1"} and len(cats) == 1

def test_changi_card():
    c = {"url": "https://www.ishopchangi.com/en/product/johnnie-walker-blue-label-1000ml-40--mp00089136",
         "text": "Johnnie Walker\nBlue Label 1000ML 40%\nS$276.60\nS$249.00\nSelling Fast\nADD TO CART", "img": "https://x/j.jpg"}
    p = changi.parse_card(c)
    assert (p.brand, p.name, p.volume_ml, p.abv, p.list_price, p.promo_price, p.stock) == ("Johnnie Walker", "Blue Label 1000ML 40%", 1000, 40, 276.6, 249.0, "熱賣中")

def test_609_card():
    p = s609.parse_card({"url": "https://www.609.com.tw/Product/111999", "text": "布坎南DELUXE-12年調和威士忌1000ml\nNT$ 899", "img": "", "title": ""})
    assert (p.brand, p.volume_ml, p.list_price) == ("Buchanan's", 1000, 899)

def test_clean():
    from crawler.clean import clean_product as C
    base = dict(site="609", brand="ml", name="諾蒂絲琴酒700ml", volume_ml=700, abv=None, list_price=999,
                promo_price=None, currency="TWD", stock=None, image="x", url="u")
    assert C(base)["brand"] == "諾蒂絲"
    assert C(dict(base, name="img-product")) is None
    assert C(dict(base, name="Nikka Frontier90週年紀念調和威士忌500", volume_ml=None))["volume_ml"] == 500
    assert C(dict(base, site="changi", brand="+1", name="OYSTER ADRIATIC GIN 700ML"))["brand"] == "Oyster"
    r = C(dict(base, site="changi", brand="The Glen Grant", name="GLEN GRANT 18YO", list_price=188, promo_price=18))
    assert (r["brand"], r["list_price"], r["promo_price"]) == ("Glen Grant", 188, None)
    assert C(dict(base, site="hk", name="- 購買葡萄酒、香檳滿HK$2,999，即送香檳杯 1套。")) is None
    assert C(dict(base, site="my9", brand="Y", name="山崎", list_price=0.0))["list_price"] is None
    assert C(dict(base, site="my9", brand="G", name="Graham's Port", abv=77))["abv"] is None
    assert C(dict(base, site="my9", brand="MY9", name="買酒網品牌開瓶器", volume_ml=None)) is None
    assert C(dict(base, site="hk", brand="WARWICK", name="Warwick 白葡萄酒"))["brand"] == "Warwick"


ICHEERS = """<html><head><meta property="og:title" content="約翰走路．「XR」21年調和蘇格蘭威士忌 | iCheers愛酒窩">
<meta name="description" content="約翰走路 XR 21年 有庫存"><meta property="og:image" content="https://www.icheers.tw/fileserver/Upload/x/a.jpg"></head>
<body><h1>約翰走路．「XR」21年調和蘇格蘭威士忌</h1><div>Johnnie Walker, "XR" Aged 21 Years Blended Scotch Whisky 21</div>
<div>750ml</div><div>#12206</div><div>酒精濃度：</div><div>40%</div><div>定價 <b>$ 2,900</b></div><div>酒窩價 <b>$</b> <b>2,298</b></div>
<div>加購價 $960</div></body></html>"""

CHATEAUX = """<html><body><h2>Lien銀蜥蜴旗艦紅酒</h2><div>產國 / 智利 產區 / Valley de Aconcagua 年份 / 2019 評分 / JS:94
廠牌 / Maquis 容量 / 750ml 含稅特惠價 / $2,200 庫存 / OK</div><img src="/images/logo.png"><img src="chateaux/Maquis lien.png"></body></html>"""

W0222_DETAIL = "瑪格麗朵酒莊 精選DOC黑皮諾紅酒 Borgo Magredo Pinot Nero 容量：750ML 酒精：12.5% 優惠價：$850 歡迎詢價！"


def test_icheers():
    from crawler.sites import icheers
    p = icheers.parse_product(ICHEERS, "https://www.icheers.tw/iCheers/Spirits/WineDetail/wine_detail/12206")
    assert (p.brand, p.volume_ml, p.abv, p.list_price, p.promo_price, p.stock) == ("Johnnie Walker", 750, 40, 2900, 2298, "有貨")
    assert p.image.endswith("a.jpg")
    urls = [("1", "u1", "2026-11-30", 1), ("2", "u2", "2026-11-30", 0), ("3", "u3", "2026-12-01", 0), ("4", "u4", "2026-11-01", 0)]
    state = {"fetched": {"3": "2026-11-20", "4": "2026-11-25", "1": "2026-12-02"}}
    assert [x[0] for x in icheers.pick(urls, state, 4)] == ["2", "3", "4", "1"]   # 沒抓過 → 有更新 → 最久沒抓


CHATEAUX_LIST = """<html><body><h1>夏朵菸酒股份有限公司</h1><table>
<tr><td><a href="products.php?type=detail&amp;pro_id=13293">Léoville Las-Cases 2018</a></td><td>$8,900</td><td>67</td></tr>
<tr><td><a href="products.php?type=detail&amp;pro_id=24499">La Mission Haut Brion 2018</a></td><td>$15,700</td><td>0</td></tr>
<tr><td><a href="products.php?type=detail&amp;pro_id=30665">Lien銀蜥蜴旗艦紅酒 2019</a></td><td>$2,200</td><td>OK</td></tr>
</table><a href="products.php?n=7&type_id=8&prolevel=6">烈酒</a><a href="products.php?n=9&type_id=12&prolevel=1">雪茄</a></body></html>"""


def test_chateaux():
    from crawler.sites import chateaux as c
    items, lists = c.parse_list(CHATEAUX_LIST, c.BASE)
    assert sorted(items) == ["13293", "24499", "30665"] and len(lists) == 1
    d = c.parse_detail("<html><body><h2>夏朵菸酒股份有限公司</h2>" + CHATEAUX.split("<body>")[1], c.BASE)
    assert (d["brand"], d["volume"], d["price"], d["stock"]) == ("Maquis", 750, 2200, "有貨")
    assert d["image"] == "https://www.chateaux.com.tw/chateaux/Maquis%20lien.png"
    p = c.build(items["30665"], d, None)
    assert (p.name, p.brand, p.volume_ml, p.list_price, p.stock) == ("Lien銀蜥蜴旗艦紅酒 2019", "Maquis", 750, 2200, "有貨")
    p = c.build(items["13293"], None, None)            # 還沒打開商品頁：用列表上的資料
    assert (p.name, p.list_price, p.stock) == ("Léoville Las-Cases 2018", 8900, "有貨")
    from crawler.sites.chateaux import split_link_text
    assert split_link_text("Léoville Las-Cases 拉斯卡斯堡 2018 $8900 (庫存67)") == ("Léoville Las-Cases 拉斯卡斯堡 2018", 8900, "有貨")
    assert c.build(items["24499"], None, None).stock == "缺貨"
    old = {"brand": "Lanessan", "volume_ml": 750, "image": "x.jpg", "list_price": 1}
    p = c.build(items["13293"], None, old)              # 沿用上次商品頁的廠牌、容量、圖片，價格用最新的
    assert (p.brand, p.volume_ml, p.image, p.list_price) == ("Lanessan", 750, "x.jpg", 8900)


def test_wine0222_structure():
    from crawler.sites import wine0222 as w
    pages = {
        w.BASE + "products_cata/all/1.htm": '<a href="/products_cata/威士忌Whisky/1.htm">威士忌</a><a href="/products/買酒推薦-酒優惠/1.htm">特惠</a>'
                                           '<a href="/products_cata/氣泡水sparklingwater/1.htm">氣泡水</a>',
        w.BASE + "products_cata/威士忌Whisky/1.htm": '<a href="/products/威士忌Whisky_哈德森/1.htm">哈德森 Hudson</a><a href="/products_cata/威士忌Whisky/2.htm">2</a>',
        w.BASE + "products_cata/威士忌Whisky/2.htm": '<a href="/products/威士忌Whisky_美國勝駿馬酒廠Sagamore/1.htm">美國勝駿馬酒廠 Sagamore</a>',
    }
    from bs4 import BeautifulSoup
    from urllib.parse import unquote
    w._soup = lambda s, url: BeautifulSoup(pages.get(unquote(url), ""), "html.parser")
    b = w.brand_pages(None)
    assert sorted(b.values()) == ["哈德森 Hudson", "美國勝駿馬酒廠 Sagamore"], b


def test_wine0222():
    from crawler.sites import wine0222
    c = {"url": "https://www.wine0222.com/products_detail/x.htm", "text": "瑪格麗朵酒莊 精選DOC黑皮諾紅酒 優惠價：$850",
         "img": "https://www.wine0222.com//upload/t_x.png", "brand": "美國勝駿馬酒廠 Sagamore"}
    p = wine0222.parse(c, W0222_DETAIL)
    assert (p.brand, p.volume_ml, p.abv, p.list_price, p.promo_price) == ("Sagamore", 750, 12.5, 850, None)




if __name__ == "__main__":  # noqa
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); print("ok", k)


def test_clean_drops_wine_fridges_and_decanters():
    from crawler.clean import clean_product
    base = dict(site="9city", brand="", volume_ml=None, abv=None, list_price=1500.0, promo_price=None,
                currency="TWD", stock=None, image=None, url="https://x/1", extra={})
    assert clean_product(dict(base, name="CASO 德國 雙溫控紅酒櫃 SW-38 38入")) is None
    assert clean_product(dict(base, name="路卡瑞司 LUCARIS 泰國 極致手工水晶醒酒器-S 1840ml", volume_ml=1840.0)) is None
    keep = clean_product(dict(base, site="changi", name="LOUIS XIII THE CLASSIC DECANTER 700ML 40%", volume_ml=700.0, abv=40.0))
    assert keep is not None


def test_clean_keeps_wine_cellars_winery():
    from crawler.clean import clean_product
    p = dict(site="my9", brand="", name="鹿躍酒莊 23號卡本內蘇維翁紅酒 2021 / Stag’s Leap Wine Cellars Cask 23 2021",
             volume_ml=750.0, abv=None, list_price=9000.0, promo_price=None, currency="TWD",
             stock=None, image=None, url="https://x/2", extra={})
    assert clean_product(p) is not None


def test_wine0222_thumb():
    from crawler.sites.wine0222 import thumb
    assert thumb("https://www.wine0222.com/upload/八八坑道_經典迷你酒組.png") == "https://www.wine0222.com/upload/t_八八坑道_經典迷你酒組.png"
    assert thumb("https://www.wine0222.com//upload/t_a.png") == "https://www.wine0222.com//upload/t_a.png"
    assert thumb(None) is None


def test_chateaux_no_image_folder():
    from crawler.sites.chateaux import parse_detail
    from crawler.clean import clean_product
    html = '<html><body><img src="chateaux/"> 廠牌 / Ata Rangi 容量 / 750ml 含稅特惠價 / $3,800</body></html>'
    assert parse_detail(html, "https://www.chateaux.com.tw/products.php?type=detail&pro_id=1")["image"] is None
    p = dict(site="chateaux", brand="X", name="Lalande Borie 拉隆柏利酒堡", volume_ml=750.0, abv=None,
             list_price=1000.0, promo_price=None, currency="TWD", stock=None,
             image="https://www.chateaux.com.tw/chateaux/", url="https://x/3", extra={})
    assert clean_product(p)["image"] is None


def test_clean_drops_site_logo_image():
    from crawler.clean import clean_product
    p = dict(site="icheers", brand="Dewar's", name="Dewar s Aged 12 Years", volume_ml=700.0, abv=40.0,
             list_price=1000.0, promo_price=None, currency="TWD", stock=None,
             image="https://www.icheers.tw/iCheers/Content/images/Logo_OG.png", url="https://x/4", extra={})
    assert clean_product(p)["image"] is None


def test_chateaux_row_vintage_and_price():
    from crawler.sites.chateaux import row_fields, with_vintage, build, _base
    r = "種類 產區 Pessac-Léognan 年份 1995 品名 Bahans Haut Brion 歐比隆堡二軍 容量 750ml 庫存 OK 現金價 8,550 評分 WA:89 詢問單"
    assert row_fields(r) == {"vintage": "1995", "volume": 750.0, "price": 8550.0, "stock": "有貨"}
    assert row_fields("年份 2018 品名 X 庫存 0 現金價 15,700")["stock"] == "缺貨"
    assert with_vintage("Lien 銀蜥蜴旗艦紅酒 2019", "2019") == "Lien 銀蜥蜴旗艦紅酒 2019"
    p = build({"name": "Bahans Haut Brion 歐比隆堡二軍", "row": r, "url": "u"}, None, None)
    assert (p.name, p.list_price, p.stock) == ("Bahans Haut Brion 歐比隆堡二軍 1995", 8550.0, "有貨")
    assert _base("Bahans Haut Brion 歐比隆堡二軍 1995") == _base("Bahans Haut Brion 歐比隆堡二軍 2004")


def test_wine0222_offer_price():
    from crawler.sites.wine0222 import offer_price
    assert offer_price("優惠價：$4380 容量：700ML 酒精：61%") == (4380.0, None)
    assert offer_price("優惠價12瓶：$3000元") == (3000.0, 12)
    assert offer_price("優惠價 : $43 80 容量：700ML") == (4380.0, None)
    assert offer_price("優惠價：$43 9 加入購物車") == (439.0, None)
    assert offer_price("優惠價：$1280 12瓶裝") == (1280.0, None)
    assert offer_price("沒有價格") == (None, None)


def test_clean_juice_and_zero_width():
    from crawler.clean import clean_product
    base = dict(site="my9", brand="", volume_ml=750.0, abv=None, list_price=120.0, promo_price=None,
                currency="TWD", stock=None, image=None, url="https://x/5", extra={})
    assert clean_product(dict(base, name="檸檬汁 / Lemon Juice")) is None
    assert clean_product(dict(base, name="KAJU-HI 100%綜合果汁沙瓦340ML(24入)")) is not None
    assert clean_product(dict(base, name="​​高登麥克菲爾 林克伍德25年"))["name"] == "高登麥克菲爾 林克伍德25年"


def test_icheers_ignores_addon_prices_and_slogan():
    from crawler.sites.icheers import parse_product
    html = '''<html><head><title>Wilson Morgan Ben Nevis 1996 威爾森 班尼富 iCheers愛酒窩 讓你窩在家就能享受威士忌</title></head><body>
    <div>選單 推薦商品 威士忌</div><h1>威爾森 班尼富 1996 18年</h1><div>700ml 酒精濃度 55%</div><div>總價$</div>
    <div>加價優惠商品</div><div>Clos Manou 750ml 定價 $1,240 加購價 $ 960</div></body></html>'''
    p = parse_product(html, "https://www.icheers.tw/iCheers/Spirits/WineDetail/wine_detail/22716")
    assert "iCheers" not in p.name and p.list_price is None and p.promo_price is None
    html2 = html.replace("<div>總價$</div>", "<div>定價 $2,900 酒窩價 $ 2,298</div>")
    p2 = parse_product(html2, "https://www.icheers.tw/iCheers/Spirits/WineDetail/wine_detail/22716")
    assert (p2.list_price, p2.promo_price) == (2900.0, 2298.0)


def test_clean_uses_site_brand_field():
    from crawler.clean import clean_product
    p = dict(site="chateaux", brand="Gordon's", name="Corton Grand Cru 高登特級園 2013", volume_ml=750.0, abv=None,
             list_price=10000.0, promo_price=None, currency="TWD", stock=None, image=None, url="u",
             extra={"brand_field": "Albert Bichot"})
    assert clean_product(p)["brand"] == "Albert Bichot"


def test_clean_all_drops_identical_looking_rows():
    from crawler.clean import clean_all
    base = dict(site="changi", brand="Hennessy", name="HENNESSY XO 1L 40%", volume_ml=1000.0, abv=40.0,
                list_price=419.0, promo_price=None, currency="SGD", stock="有貨", image=None, extra={})
    out, _ = clean_all([dict(base, url="https://a/1"), dict(base, url="https://a/2"), dict(base, url="https://a/3", list_price=399.0)])
    assert [p["url"] for p in out] == ["https://a/1", "https://a/3"]


def test_changi_shared_image_goes_to_owner():
    from crawler.common import Product
    from crawler.sites.changi import fix_shared_images
    img = "https://ishopchangi.scene7.com/is/image/changiairport/mp00088855-1-courvoisier-1726818310663"
    a = Product(site="changi", brand="Martell", name="Martell Noblige Noir 1000ML 40%", image=img, url="u1")
    b = Product(site="changi", brand="Courvoisier", name="COURVOISIER VSOP 1000ML 40%", image=img, url="u2")
    c1 = Product(site="changi", brand="Hendrick's", name="HENDRICK'S GIN 1000ML", image="https://x/image1_2026.jpeg", url="u3")
    c2 = Product(site="changi", brand="Craggy Range", name="CRAGGY RANGE TE MUNA 750ML", image="https://x/image1_2026.jpeg", url="u4")
    fix_shared_images([a, b, c1, c2])
    assert (a.image, b.image, c1.image, c2.image) == (None, img, None, None)


def test_parse_abv_chinese_degree():
    from crawler.common import parse_abv
    assert parse_abv("貴州茅台 飛天53度醬香型白酒 500毫升") == 53.0
    assert parse_abv("精米步合40度") is None
    assert parse_abv("建議侍酒溫度：16-18度，搭配牛排", strict=True) is None
    assert parse_abv("金門高粱 58度 600ml", strict=True) == 58.0


def test_609_detail_table():
    from crawler.sites.s609 import detail_info
    html = '<table><tr><th>酒精濃度</th><th>產地</th><th>容量</th></tr><tr><td>48%</td><td>日本</td><td>500ml</td></tr></table>'
    assert detail_info(html) == {"abv": 48.0, "volume": 500.0}


def test_abv_note_markers():
    from crawler.common import Product, mark_abv_checked, carry_abv
    p = Product(site="609", brand="", name="x", url="u")
    mark_abv_checked(p)
    assert p.extra == {"no_abv": 1}
    q = Product(site="609", brand="", name="x", url="u")
    carry_abv(q, {"extra": {"no_abv": 1}})
    assert q.extra == {"no_abv": 1} and q.abv is None
    r = Product(site="609", brand="", name="x", url="u")
    carry_abv(r, {"abv": 43.0})
    assert r.abv == 43.0 and not r.extra


def test_changi_page_abv():
    from crawler.sites.changi import page_abv
    assert page_abv("Product details\nAlcohol percentage:40\nVolume: 1000ml") == 40.0
    assert page_abv("Wine & Spirits") is None


def test_parse_abv_in_description():
    from crawler.common import parse_abv
    assert parse_abv("這款威士忌以 46% vol 裝瓶", strict=True) == 46.0
    assert parse_abv("酒精度數為 43%", strict=True) == 43.0
    assert parse_abv("100% 麥芽釀造，精選 12% 雪莉桶", strict=True) is None


def test_dutyzero_api_product():
    from crawler.sites.hkairport import api_product, _items
    it = {"productId": "p15919844", "title": "Octomore 16.1 艾雷島單一麥芽威士忌 700毫升", "price": 1350,
          "masterCategoryId": 3003, "stock": 8, "showSaleOut": False, "mainPic": "//pic.cdfmembers.com/a.png"}
    desc = {"moduleList": [{"title": "商品參數", "propertyList": [{"key": "品牌", "value": "Octomore"},
            {"key": "容量", "value": "700毫升"}, {"key": "酒精度", "value": "59.3"}]}]}
    p = api_product(it, desc)
    assert (p.abv, p.volume_ml, p.list_price, p.stock, p.brand) == (59.3, 700.0, 1350.0, "有貨", "Octomore")
    assert p.url.endswith("/item/p15919844") and p.image == "https://pic.cdfmembers.com/a.png"
    assert _items({"count": 1, "productList": [it]}) == [it]


def test_clean_drops_glassware():
    from crawler.clean import clean_product
    base = dict(site="9city", brand="", volume_ml=340.0, abv=None, list_price=1200.0, promo_price=None,
                currency="TWD", stock=None, image=None, url="https://x/g", extra={})
    assert clean_product(dict(base, name="BOHEMIA 捷克 Attimo 白酒杯 340ml x6")) is None
    assert clean_product(dict(base, name="路卡瑞司 LUCARIS 泰國 上海系列 分酒杯 285ml x6")) is None
    keep = dict(base, site="icheers", abv=46.0, volume_ml=700.0,
                name="Kilchoman Machir Bay 齊侯門 馬齊爾灣 威士忌禮盒 附二入聞香杯")
    assert clean_product(keep) is not None


def test_clean_strips_view_see_prefix():
    from crawler.clean import clean_product
    p = dict(site="wine0222", brand="", name="view see 東方命 市說新語系列 Inchgower 2016 7YO", volume_ml=700.0, abv=None,
             list_price=3000.0, promo_price=None, currency="TWD", stock=None, image=None, url="https://x/v", extra={})
    assert clean_product(p)["name"] == "東方命 市說新語系列 Inchgower 2016 7YO"


def test_609_part_html():
    from crawler.sites.s609 import parse_part_html, parse_card
    html = '''<div class="card mb-3"><div class="card-heading"><h6>麥卡倫12年雪莉單桶單一純麥威士忌700ml</h6></div>
    <div class="card-body"><a href="/Product/11011674"><img src="/Images/a.jpg"></a><p>NT$：3,200</p></div></div>'''
    c = parse_part_html(html)[0]
    p = parse_card(c)
    assert (p.url, p.name, p.volume_ml) == ("https://www.609.com.tw/Product/11011674", "麥卡倫12年雪莉單桶單一純麥威士忌700ml", 700.0)


def test_brand_estate_name():
    from crawler import brands
    from crawler.sites.icheers import en_belongs
    assert brands.normalize(None, "Chateau Lanessan Chateau Lanessan 2003 拉尼頌堡") == "Château Lanessan"
    assert brands.normalize(None, "Chateau Margaux 2015 瑪歌堡") == "Château Margaux"
    assert not en_belongs("Malvasia Fina", "Chateau Lanessan 2003 拉尼頌堡")


def test_icheers_pick_skips_dead_and_prefers_recent():
    from crawler.sites.icheers import pick
    urls = [("1", "u1", "2019-01-01", 0), ("2", "u2", "2026-11-01", 0), ("3", "u3", "2026-12-01", 0),
            ("4", "u4", "2026-12-05", 0)]
    state = {"fetched": {"4": "2026-11-20"}, "dead": {"3": "2026-12-02"}}
    got = [pid for pid, _ in pick(urls, state, 10, today="2026-12-11")]
    # 3 剛確認下架 → 跳過；沒抓過的 2（較新）排在 1 前面；4 網站有更新 → 接在後面
    assert got == ["2", "1", "4"]


def test_icheers_preorder_price_in_meta():
    from crawler.sites.icheers import parse_product
    html = '''<html><head><title>Domaine Claude Dugat Bourgogne Rouge 2014 克勞杜卡酒莊</title>
    <meta name="description" content="有庫存；預購優惠價$2,490；Burghound 86-88 / 100分"></head>
    <body><h1>克勞杜卡酒莊 布根地紅酒 2014</h1><div>750ml</div><div>總價$</div></body></html>'''
    p = parse_product(html, "https://www.icheers.tw/iCheers/Wine/WineDetail/wine_detail/12874")
    assert p.list_price == 2490.0


def test_icheers_wine_only():
    from crawler.sites import icheers
    from crawler.clean import clean_all
    w = "https://www.icheers.tw/iCheers/Wine/WineDetail/wine_detail/12874"
    assert icheers.is_wine(w)
    assert icheers.is_wine("https://www.icheers.tw/iCheers/mWine/WineDetail/wine_detail/1")
    assert not icheers.is_wine("https://www.icheers.tw/iCheers/Spirits/WineDetail/wine_detail/12206")
    assert not icheers.is_wine("https://www.icheers.tw/iCheers/Sake/WineDetail/wine_detail/3")
    rows = [{"site": "icheers", "url": w, "name": "Penfolds, Bin 389 紅酒"},
            {"site": "icheers", "url": w, "name": "Clos du Val Napa 紅酒"},
            {"site": "icheers", "url": "https://www.icheers.tw/iCheers/Spirits/WineDetail/wine_detail/12206", "name": "威士忌"},
            {"site": "my9", "url": "https://www.my9.com.tw/products/x", "name": "威士忌"}]
    assert [r["name"] for r in icheers.wine_only(rows)] == ["Penfolds, Bin 389 紅酒", "Clos du Val Napa 紅酒", "威士忌"]   # 只拿掉 iCheers 非葡萄酒；其他網站不動
    kept, _ = clean_all([dict(r, brand="X", list_price=1000) for r in rows])
    assert not any(r["site"] == "icheers" and "Spirits" in r["url"] for r in kept)


def test_icheers_name_with_dash():
    from crawler.sites.icheers import parse_product, cut_site_name
    assert cut_site_name("Dom Perignon Brut 2015 香檳王 | iCheers愛酒窩") == "Dom Perignon Brut 2015 香檳王"
    names = set()
    for c in ("Green", "Purple"):
        t = f'Veuve Clicquot, "La Grande Dame" Brut (Gift Box - {c}) 2015 凱歌香檳.[貴婦]年份不甜香檳 iCheers愛酒窩 ─ 讓你窩在家就能享受葡萄酒'
        h = f"<html><head><meta property='og:title' content='{t}'><title>{t}</title></head><body><div>750ml</div><div>單價 $ 7,380</div></body></html>"
        p = parse_product(h, "https://www.icheers.tw/iCheers/Wine/WineDetail/wine_detail/1")
        assert p and c in p.name and "2015" in p.name and "iCheers" not in p.name
        names.add(p.name)
    assert len(names) == 2


def test_changi_blocked_page():
    from crawler.sites.changi import blocked_text
    assert blocked_text("ERROR: The request could not be satisfied", "403 ERROR Request blocked.")
    assert not blocked_text("Wine & Spirits | iShopChangi", "HIBIKI 12 YEAR OLD 700ML 43% S$238.60")


def test_ninecity_inquiry_only_product_has_no_price():
    from crawler.sites.ninecity import parse_product
    foot = "<div>回上一頁 酒品介紹 立即詢價 百樂門 Benromach 15年 會員價$2,256 53%</div>"
    head = "<title>麥卡倫 30年 雙桶｜洋酒城 9City</title><h1>麥卡倫 The Macallan 30年 雙桶</h1><div>產區 酒精濃度 包裝 蘇格蘭 "
    p = parse_product(head + "43% 盒裝 請加入會員才可詢價</div>" + foot, "https://www.9city.com.tw/product/P1")
    assert p.list_price is None and p.promo_price is None and p.abv == 43
    p = parse_product(head + "43% 盒裝 建議售價 $ 3,400 會員特價 $ 2,438 ( 700ml ) 容量規格 700ml</div>" + foot, "https://www.9city.com.tw/product/P1")
    assert (p.list_price, p.promo_price, p.volume_ml) == (3400, 2438, 700)


def test_icheers_volume_from_main_product():
    from crawler.sites.icheers import parse_product
    for v, ml in (("1.5L", 1500), ("375ml", 375), ("750ml", 750)):
        h = f"<html><head><title>Penfolds Bin 9</title></head><body>暢銷酒款 750ml 2021<h2>Penfolds Bin 9</h2><div>2012 {v} #37520 定價 $ 2,960 酒窩價 $ 2,580</div></body></html>"
        assert parse_product(h, "https://www.icheers.tw/iCheers/Wine/WineDetail/wine_detail/37520").volume_ml == ml


def test_wine0222_price_followed_by_year():
    from crawler.sites.wine0222 import offer_price
    assert offer_price("優惠價：$3000 112 年雙十")[0] == 3000
    assert offer_price("優惠價：$43 9")[0] == 439


def test_abv_makes_sense():
    from crawler.clean import abv_makes_sense as ok
    assert not ok("奔富 Penfolds BIN389 卡貝納施赫 紅酒", 53)
    assert not ok("格蘭利威 三桶熟成單一麥芽威士忌", 10)
    assert not ok("野格利口酒 / Jagermeister", 70)
    assert ok("金門皇家酒廠 白酒之王 三年陳高", 56) and ok("馬爹利 XO大香檳區", 40) and ok("古登卡露斯威士忌啤酒", 11.7)


def test_icheers_volume_from_image_path():
    from crawler.clean import clean_product
    p = clean_product({"site": "icheers", "name": "Clos X Rouge 2019 紅酒", "brand": "Clos X", "volume_ml": 750.0, "abv": None, "list_price": 3000.0,
                       "currency": "TWD", "image": "https://www.icheers.tw/fileserver/a/VT2019/VL01500/b.jpg", "url": "https://www.icheers.tw/iCheers/Wine/WineDetail/wine_detail/1"})
    assert p["volume_ml"] == 1500
