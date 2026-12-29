"""存檔前的統一清理：不管哪個網站、哪次抓的資料，都過這一關。

會做的事：
- 品牌：是單位（ml）、數字、促銷字（+1、滿6件…）時重新從品名判斷；統一大小寫
- 品名：無效（img-product）的整筆剔除；促銷公告、非酒類商品（開瓶器、酒杯…）剔除
- 容量：品名結尾是 500 / 700 / 750 這類常見容量但沒寫 ml 時補上
- 濃度：超過 72% 或低於 0.5% 視為抓錯，清空
- 價格：0 元當作沒有價格；促銷價 ≥ 訂價時只留一個；促銷價不到訂價 25% 視為抓錯，清空促銷價
- 庫存：統一成 有貨 / 缺貨 / 少量 / 熱賣中 / 可訂購
"""
from __future__ import annotations

import re

from . import brands
from .common import parse_volume

UNIT_OR_NUM = re.compile(r"^(\d+\s*)?(ml|cl|l|lt|ltr|abv|vol|yo|yrs?|years?|x|毫升|公升)$|^[\d\W_]+$", re.I)
PROMO = re.compile(r"^[+\-–•]|折|滿\s*\d|贈|送|活動|優惠|特價|限時|指定產品|gift ?wrap|exclusive|buy \d|get \d|% off", re.I)
GENERIC_NAME = re.compile(r"^(img|image|pic|photo|picture|product|thumb|商品|圖片|商品圖)[-_ ]?[\w-]*$"
                          r"|^(產品介紹|商品介紹|產品資訊|首頁|special offer|限量特惠)$|股份有限公司$", re.I)
PROMO_NAME = re.compile(r"^[\-–•*]|滿\s*(HK\$|NT\$|\$)?\s*[\d,]+.{0,12}(送|贈|折)|即送|即贈|購買.{0,20}滿", re.I)
NOT_LIQUOR = re.compile(r"開瓶器|酒杯|杯組|醒酒器|冰桶|酒架|禮袋|提袋|購物袋|紅櫻桃|糖漿|小菜|零食|雪茄剪|"
                        r"opener|decanter|corkscrew|wine glass|tumbler|ice bucket", re.I)
# 酒櫃、醒酒器：品名上常寫容量（1840ml、28入），所以有容量也剔除，除非標了酒精濃度（例如路易十三 Decanter 40%）
EQUIPMENT = re.compile(r"酒櫃|醒酒器|醒酒瓶|醒酒壺|杯\s*[\d.]*\s*ml\s*[x×]\s*\d|杯\s*[x×]\s*\d|試酒杯|水晶杯|杯墊|^BOHEMIA\b")  # 不用英文 wine cellar：很多酒莊叫 Wine Cellars
# 飲料（不管有沒有容量都剔除）
DRINK_NOT_ALCOHOL = re.compile(r"能量飲料|red ?bull|礦泉水|氣泡水|蘇打水|汽水|通寧水|碳酸水|可爾必思|無酒精|non-?alcoholic|0% alcohol|"
                               r"mineral water|soda water|tonic water|sparkling water|ginger ale|\bwater$|"
                               r"(?<!酒)(萊姆汁|檸檬汁|石榴汁|柳橙汁|果汁|糖漿|香蜜)(?!.*(酒|沙瓦|調飲|highball|sour|chu))|\b(lemon|lime|grenadine|orange)\s+juice\b|\bsyrup\b", re.I)
COMMON_ML = (50, 100, 180, 187, 200, 300, 330, 350, 375, 500, 700, 720, 750, 1000, 1500, 1750, 1800, 3000)
NAME_ONLY_BRAND = {"609", "9city"}   # 這些網站沒有品牌欄位，品牌一律從品名判斷
STOCK_MAP = [
    (re.compile(r"缺貨|售完|售罄|sold out|out of stock", re.I), "缺貨"),
    (re.compile(r"少量|few left|僅剩", re.I), "少量"),
    (re.compile(r"熱賣|selling fast", re.I), "熱賣中"),
    (re.compile(r"可訂購|預購|pre-?order", re.I), "可訂購"),
    (re.compile(r"有貨|現貨|in stock", re.I), "有貨"),
]


# 只由類別、產區、等級、品種組成的字串不是品牌（樟宜商品卡的「Gift」「Spanish Wines」「Bordeaux Grand Cru」）
GENERIC_WORDS = set("""gift gifts set sets wine wines spanish french italian australian chilean bordeaux bourgogne burgundy
champagne chateau château domaine grand cru premier 1er diverse flavours flavors selection selections assorted mixed whisky whiskey spirits
malvasia fina tempranillo cabernet sauvignon merlot pinot noir chardonnay riesling syrah shiraz red white rose rosé
sparkling still dessert sweet dry fine rare old collection exclusive limited edition""".split())


GENERIC_FIELD = {"威士忌禮盒", "葡萄酒禮盒", "香檳", "香檳產區", "果實酒", "法國餐酒", "膜拜酒", "艾碧斯"}


def bad_brand(b: str | None) -> bool:
    b = (b or "").strip()
    words = re.findall(r"[A-Za-zÀ-ÿ0-9]+", b.lower())
    return (not b) or bool(UNIT_OR_NUM.match(b) and b not in ("1792",)) or (
        bool(PROMO.search(b)) and not re.search(r"[A-Za-z]{4,}", b)) or len(b) > 30 or (
        bool(words) and not re.search(r"[\u3400-\u9fff]", b) and all(w in GENERIC_WORDS for w in words))


PRICE_NAME = re.compile(r"^(建議價|建議售價|會員價|售價|特價|優惠價|價格|定價|原價|NT\$|S\$|HK\$|\$)\s*[:：]?\s*(NT\$|\$)?\s*[\d,]", re.I)


def name_from_image(url: str | None) -> str:
    """圖片檔名常就是品名，例如 …/藏元梅酒500.jpg → 藏元梅酒500。"""
    from urllib.parse import unquote
    if not url:
        return ""
    base = unquote(url.split("?")[0].rstrip("/").split("/")[-1])
    base = re.sub(r"\.(jpe?g|png|webp|gif)$", "", base, flags=re.I)
    base = re.sub(r"[（(]?主推圖[)）]?|[-_ ]?\d{0,2}$(?<=[-_ ]\d)|^\d+[-_]", "", base).strip(" -_")
    # 檔名要像品名：有中文或英文字，而且不是一串亂碼編號
    if len(base) < 3 or not re.search(r"[\u3400-\u9fffA-Za-z]{2,}", base) or re.fullmatch(r"[\w-]{16,}", base):
        return ""
    return base


GOODS = re.compile(r"酒杯|手工(水)?杯|吐桶|儲酒瓶|周邊|原廠贈品|積木文化|book series|《[^》]+》|擦拭巾|禮品 |帆布包|肩背包|polo\s*衫|無梗杯", re.I)
WINE_WORD = re.compile(r"紅酒|白酒|粉紅酒|香檳|葡萄酒|cabernet|chardonnay|merlot|pinot|sauvignon|champagne|syrah|shiraz", re.I)
SPIRIT_WORD = re.compile(r"whisk|威士忌|白蘭地|brandy|cognac|[干甘]邑|琴酒|\bgin\b|vodka|伏特加|高粱|陳高|金門|馬祖|白干|\brum\b|蘭姆|tequila|龍舌蘭|"
                         r"marc|渣釀|grappa|大麴|大曲|茅台|五糧|baijiu|桶|cask|單一產區|白酒之王|xo|vsop|利口|liqueur|absinth|艾碧斯|度", re.I)
STRONG = re.compile(r"威士忌|whisk(?:e)?y|cognac|[干甘]邑|vodka|伏特加", re.I)
MILD = re.compile(r"奶|cream|利口|liqueur|highball|soda|調酒|罐|梅酒|cola|可樂|honey|apple|peach|蜂蜜|啤酒|beer|冰酒|紅酒|白酒|葡萄酒|沙瓦", re.I)


def abv_makes_sense(name: str, abv: float) -> bool:
    """濃度跟酒種對不上（紅酒 53%、威士忌 10%、野格 70%）＝抓到別的數字，寧可空白。"""
    if WINE_WORD.search(name) and not SPIRIT_WORD.search(name):
        return abv <= 23
    if STRONG.search(name) and not MILD.search(name):
        return abv >= (30 if re.search(r"vodka|伏特加", name, re.I) else 36)
    if re.search(r"j[aä]germeister|野格", name, re.I):
        return abv <= 45
    return True


def clean_product(p: dict) -> dict | None:
    """回傳清理後的商品；不該出現在比價表的回傳 None。"""
    p = dict(p)
    # 圖片網址只到資料夾（例如 …/chateaux/）其實沒有圖，當作沒有圖片
    if p.get("image") and re.search(r"/$", p["image"].split("?")[0]):
        p["image"] = None
    # 網頁是 https，http 圖片會被瀏覽器擋或自動改成 https：直接改好
    if (p.get("image") or "").startswith("http://"):
        p["image"] = "https://" + p["image"][7:]
    # 商品沒圖時網站拿自己的 logo 當 og:image（iCheers 的 Logo_OG.png）
    if p.get("image") and re.search(r"logo[^/]*$", p["image"].split("?")[0], re.I):
        p["image"] = None
    name = re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", p.get("name") or "")   # 看不見的零寬字元
    name = re.sub(r"\s+", " ", name).strip()
    name = re.sub(r"^(?:(?:view|see)\s+)+(?=\S)", "", name, flags=re.I)   # 網站按鈕文字「view see」跑進品名
    # 去掉開頭的標點和「(箱購優惠)」這類促銷前綴
    name = re.sub(r"^[.．·•\-–\s]+", "", name)
    name = re.sub(r"^[（(【\[](箱購|限時|限量|特價|優惠|預購|新品)[^)）】\]]{0,8}[)）】\]]\s*", "", name)
    if "$" in name and p.get("site") == "chateaux":
        name = re.split(r"\s*\$\s*\d", name)[0].strip()
    if not name or GENERIC_NAME.match(name) or PRICE_NAME.match(name):
        name = name_from_image(p.get("image"))      # 卡片上沒品名時，改用圖片檔名
    # 沒有商品網址又沒有容量的，通常是活動橫幅（例如「9週年精選香檳」），不是商品
    if not p.get("url") and not p.get("volume_ml") and not re.search(r"\d+\s*(ml|毫升|cl|l)\b", name, re.I):
        return None
    if not name or GENERIC_NAME.match(name) or PROMO_NAME.search(name):
        return None
    if NOT_LIQUOR.search(name) and not p.get("volume_ml"):
        return None
    if EQUIPMENT.search(name) and not p.get("abv"):
        return None
    if p.get("site") == "icheers":
        if GOODS.search(name) and not re.search(r"雙杯|附\w{0,3}杯|\d+\s*ml", name, re.I):     # 酒杯、書、背包（酒款附杯的禮盒保留）
            return None
        name = re.sub(r"(?<=[a-zà-ÿ])SS(?=[a-zà-ÿ]|\b)", "ss", name)      # 網站把 ss 寫成 SS（GlaSSes、BaroSSa）
        name = re.sub(r"^(.{8,60}?)\s+\1(?=\s)", r"\1", name)              # 酒莊名重複兩次
    if re.match(r"(原廠)?贈品", name):          # 贈品（不能單獨購買）
        return None
    if DRINK_NOT_ALCOHOL.search(name) or (p.get("extra") or {}).get("type") == "無酒精":
        return None
    p["name"] = name

    # 品牌
    field = ((p.get("extra") or {}).get("brand_field") or "").strip()
    if field in GENERIC_FIELD:           # 609 的「威士忌禮盒」「香檳」是分類，不是品牌
        p["brand"] = brands.normalize(None, name)
    elif field and not bad_brand(field):
        # 網站有給廠牌欄（夏朵）：只用廠牌欄，不拿品名對中文表（「高登特級園」是 Corton，不是 Gordon's）
        p["brand"] = brands.normalize(field, "")
    elif p["site"] in NAME_ONLY_BRAND or bad_brand(p.get("brand")):
        p["brand"] = brands.normalize(None, name)
    else:
        p["brand"] = brands.normalize(p.get("brand"), name)
    if bad_brand(p["brand"]):
        p["brand"] = brands.normalize(None, re.sub(r"^[^\w㐀-鿿]+", "", name))

    p["brand"] = re.sub(r"\s*產國.*$", "", p["brand"]).strip() or p["brand"]     # 夏朵「八海醸造 產國 日本新潟」

    # 容量
    v = p.get("volume_ml")
    # iCheers 圖片網址寫了容量（…/VT2019/VL01500/…＝1.5L）：以前頁首的 750ml 被誤抓，用它校正
    m = re.search(r"/VL(\d{5})/", p.get("image") or "") if p["site"] == "icheers" and v in (None, 750) else None
    if m and 100 <= int(m.group(1)) <= 18000 and int(m.group(1)) != 750:
        v = p["volume_ml"] = float({15001: 15000}.get(int(m.group(1)), int(m.group(1))))
    m = re.search(r"[（(]\s*(\d(?:\.\d+)?)\s*L\s*[)）]", name)
    if m and p["site"] == "my9":                 # 品名寫明 (1L)，網站容量欄卻填 700
        v = p["volume_ml"] = float(m.group(1)) * 1000
    if v is None:
        v = p["volume_ml"] = parse_volume(name)
    if v is None:
        m = re.search(r"(?<![\d.])(\d{2,4})\s*$", name)
        if m and int(m.group(1)) in COMMON_ML:
            p["volume_ml"] = float(m.group(1))
    elif not (5 <= v <= 20000):
        p["volume_ml"] = None

    # 濃度
    a = p.get("abv")
    if a is not None and not (0.5 <= a <= 72):
        p["abv"] = None
    elif a is not None and (not abv_makes_sense(name, a) or (
            # DUTY ZERO 商品說明的「30%」多半是警語／範圍，不是這瓶酒的濃度（皇家禮炮、路易十三、格蘭菲迪都寫 30）
            p["site"] == "hk" and a == 30 and not re.search(r"力[嬌娇]|liqueur|limoncino|伏特加", name, re.I))):
        p["abv"] = None

    # 價格
    lp, pp = p.get("list_price") or None, p.get("promo_price") or None
    if lp and pp:
        if pp >= lp:
            lp, pp = max(lp, pp), None if pp == lp else min(lp, pp)
            if pp is not None:          # 兩個價格順序反了：大的當訂價
                lp, pp = max(lp, pp), min(lp, pp)
        elif pp < lp * 0.25:
            pp = None                   # 打 2.5 折以下幾乎不可能，是抓到別的數字
    if lp is None and pp is not None:
        lp, pp = pp, None
    # 台幣價格以容量來看低得不合理（750ml 不到 113 元）：多半把「65折」「12瓶」讀成價格，清掉
    vol = p.get("volume_ml") or 0
    if p.get("currency") == "TWD" and lp and vol >= 250 and (pp or lp) < vol * 0.15 and not re.search(r"\d+\s*(瓶|入)", name):
        lp, pp = None, None
    p["list_price"], p["promo_price"] = lp, pp

    # 庫存
    s = p.get("stock")
    if s:
        p["stock"] = next((lab for rx, lab in STOCK_MAP if rx.search(s)), None)
    return p


def clean_all(products: list[dict]) -> tuple[list[dict], int]:
    # iCheers 只留葡萄酒（2026/12 使用者要求）
    from .sites.icheers import wine_only
    n0 = len(products)
    products = wine_only(products)
    pre_dropped = n0 - len(products)
    # 同一網站同一個品名出現 30 次以上，幾乎一定是抓到網頁標題（例如公司名稱），整批剔除
    from collections import Counter
    rep = Counter((p.get("site"), (p.get("name") or "").strip()) for p in products)
    bad = {k for k, c in rep.items() if c >= 30}
    products = [p for p in products if (p.get("site"), (p.get("name") or "").strip()) not in bad]
    out, dropped, seen = [], pre_dropped + sum(c for k, c in rep.items() if k in bad), set()
    for p in products:
        c = clean_product(p)
        key = (c["site"], c.get("url") or c["name"]) if c else None
        # 網頁上看起來一模一樣的兩列（同站、同品名、同容量、同價格、同庫存，只是網址不同）只留一列
        look = (c["site"], c["name"].lower(), c.get("volume_ml"), c.get("list_price"), c.get("promo_price"), c.get("stock")) if c else None
        if c is None or key in seen or look in seen:
            dropped += 1
            continue
        seen.add(key)
        seen.add(look)
        out.append(c)
    return out, dropped
