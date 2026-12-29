"""wine0222 (https://www.wine0222.com/)

結構：分類頁列出「品牌」→ 品牌頁列出商品（品名、優惠價、圖片）→ 商品頁有「容量：750ML」「酒精：12.5%」。
1. 從 /products_cata/all/N.htm 逐頁收集所有品牌頁（/products/{分類}_{品牌}/N.htm）
2. 品牌頁收集商品卡：品名、優惠價、圖片、商品頁網址
3. 打開商品頁補容量、濃度
網站寫明「價格僅供參考，歡迎詢價」，也沒有庫存資訊，所以庫存欄留空。
氣泡水、無酒精飲料、周邊商品不抓。
"""
from __future__ import annotations

import re
import time
from urllib.parse import urljoin, unquote

from bs4 import BeautifulSoup

from datetime import date

from ..common import (Product, session, get, parse_volume, parse_abv, to_num, clean, abs_url, log, sample,
                      previous_products, load_state, save_state, mark_abv_checked, carry_abv)
from .. import brands

SITE = "wine0222"
BASE = "https://www.wine0222.com/"
SKIP_CAT = re.compile(r"氣泡水|sparklingwater|無酒精|Non-Alcoholic|Merchandise|周邊", re.I)
MAX_PAGES = 600
BAD_NAME = re.compile(r"^(產品介紹|商品介紹|產品資訊|首頁|special offer|限量特惠|買酒推薦.*)$", re.I)
MAX_DETAILS = 800          # 每天輪流打開的商品頁數（補容量、濃度）


def thumb(url: str | None) -> str | None:
    """商品頁 og:image 指向原圖 /upload/名稱.png；網站頁面上實際顯示的是 /upload/t_名稱.png，改用網站自己在用的這張（網頁上若載入失敗會再試另一種）。"""
    if url and re.search(r"wine0222\.com/+upload/(?!t_)", url):
        return re.sub(r"(/upload/)(?!t_)", r"\1t_", url, count=1)
    return url


def _soup(s, url):
    return BeautifulSoup(get(s, url, retries=2).text, "html.parser")


def _pages(s, first_url: str, max_pages: int = 30):
    """依序打開 …/1.htm、…/2.htm …，直到沒有下一頁。"""
    url, n = first_url, 0
    while url and n < max_pages:
        n += 1
        try:
            soup = _soup(s, url)
        except Exception as e:  # noqa: BLE001
            log.warning("wine0222 頁面失敗 %s：%s", url, e)
            return
        yield url, soup
        nxt = re.sub(r"/(\d+)\.htm$", lambda m: f"/{int(m.group(1)) + 1}.htm", url)
        hrefs = {unquote(urljoin(url, a["href"])) for a in soup.find_all("a", href=True)}
        url = nxt if unquote(nxt) in hrefs else None


def brand_pages(s) -> dict[str, str]:
    """{品牌頁網址: 品牌名稱}。結構：全部 → 酒類分類（products_cata）→ 品牌（products/分類_品牌）。"""
    cats, out = [], {}

    def collect(start, max_pages):
        for url, soup in _pages(s, start, max_pages):
            if not soup.find_all("a", href=True):
                log.warning("wine0222 頁面沒有連結（網站可能暫時異常）%s：%s", url,
                            clean(soup.get_text(" "))[:150])
            for a in soup.find_all("a", href=True):
                href = urljoin(url, a["href"])
                if "/products_cata/" in href and "/all/" not in href and not SKIP_CAT.search(unquote(href)):
                    key = re.sub(r"/\d+\.htm$", "/1.htm", href)
                    if key not in cats:
                        cats.append(key)
    # 分類頁 → 抓不到改看首頁選單 → 還是沒有就等 1 分鐘再試一次（2026/12/20 網站暫時異常，一次就放棄了）
    for attempt in range(2):
        collect(f"{BASE}products_cata/all/1.htm", 5)
        if not cats:
            collect(BASE, 1)
        if cats:
            break
        if attempt == 0:
            log.warning("wine0222 找不到酒類分類，1 分鐘後再試一次")
            time.sleep(60)
    log.info("wine0222 找到 %d 個酒類分類", len(cats))
    for cat in cats:
        for url, soup in _pages(s, cat, 30):
            for a in soup.find_all("a", href=True):
                href = urljoin(url, a["href"])
                if "/products/" in href and not SKIP_CAT.search(unquote(href)):
                    key = re.sub(r"/\d+\.htm$", "/1.htm", href)
                    name = clean(a.get_text(" ")) or ((a.find("img") or {}).get("alt") or "")
                    if key not in out or (name and not out[key]):
                        out[key] = name
    log.info("wine0222 找到 %d 個品牌頁", len(out))
    return out


def products_in_brand(s, url: str, brand_name: str) -> list[dict]:
    items, pages = [], 0
    while url and pages < 20:
        pages += 1
        try:
            soup = _soup(s, url)
        except Exception as e:  # noqa: BLE001
            log.warning("wine0222 品牌頁失敗 %s：%s", url, e)
            break
        for a in soup.find_all("a", href=True):
            href = urljoin(url, a["href"])
            if "/products_detail/" not in href and "/products3_detail/" not in href:
                continue
            card = a
            for _ in range(5):          # 往外找到包含價格的商品卡
                if card.parent is None:
                    break
                card = card.parent
                if "優惠價" in card.get_text() or "$" in card.get_text():
                    break
            text = clean(card.get_text(" "))
            img = card.find("img")
            items.append({"url": href.split("#")[0], "text": text,
                          "img": abs_url(url, img.get("src")) if img and img.get("src") else None,
                          "brand": brand_name})
        nxt = re.sub(r"/(\d+)\.htm$", lambda m: f"/{int(m.group(1)) + 1}.htm", url)
        has_next = any(urljoin(url, a["href"]) == nxt for a in soup.find_all("a", href=True))
        url = nxt if has_next else None
    return items


def crawl(limit: int | None = None) -> list[Product]:
    s = session()
    cards: dict[str, dict] = {}
    for i, (burl, bname) in enumerate(brand_pages(s).items(), 1):
        if i > MAX_PAGES:
            break
        for c in products_in_brand(s, burl, bname):
            old = cards.get(c["url"])
            if not old or len(c["text"]) > len(old["text"]):
                cards[c["url"]] = c
        if limit and len(cards) >= limit:
            break
    log.info("wine0222 找到 %d 個商品", len(cards))
    if not cards:
        raise RuntimeError("找不到任何商品")
    # 商品頁每天只輪流打開一部分：沒抓過的優先，其次最久沒抓的；沒輪到的沿用上次的容量、濃度
    prev = {p["url"]: p for p in previous_products(SITE) if p.get("url")}
    state = load_state(SITE)
    fetched = state.setdefault("fetched", {})
    urls = list(cards)
    todo = set(sorted(urls, key=lambda u: (u in fetched, fetched.get(u, "")))[: (limit or MAX_DETAILS)])
    log.info("wine0222 這次打開 %d 個商品頁（其餘沿用上次）", len(todo))
    today = date.today().isoformat()
    out, n = [], 0
    for c in cards.values():
        detail = ""
        if c["url"] in todo:
            n += 1
            if n % 100 == 0:
                log.info("wine0222 商品頁進度 %d / %d", n, len(todo))
            try:
                soup = _soup(s, c["url"])
                for t in soup(["script", "style"]):
                    t.decompose()
                detail = clean(soup.get_text(" "))
                og = soup.find("meta", attrs={"property": "og:image"})
                if og and og.get("content"):
                    c["img"] = thumb(abs_url(c["url"], og["content"]))
                og_t = soup.find("meta", attrs={"property": "og:title"})
                t = clean(og_t.get("content")) if og_t and og_t.get("content") else (clean(soup.title.get_text()) if soup.title else "")
                t = re.split(r"\s*[|｜\-–]\s*(?:wine0222|酒|.*有限公司)", t)[0].strip()
                if t and not BAD_NAME.search(t):
                    c["name"] = t
                fetched[c["url"]] = today
            except Exception as e:  # noqa: BLE001
                log.warning("wine0222 商品頁失敗 %s：%s", c["url"], e)
            sample(SITE, c["url"], detail or c["text"])
        p = parse(c, detail)
        if p:
            old = prev.get(p.url) or {}
            if not detail:                   # 沒輪到：沿用上次商品頁的資料
                p.volume_ml = p.volume_ml or old.get("volume_ml")
                carry_abv(p, old)
            else:
                mark_abv_checked(p)
                if old.get("name") and not c.get("name"):
                    p.name = old["name"]
            out.append(p)
    save_state(SITE, state)
    return out


# 「優惠價：$43」「9」：網頁把價格拆成兩個連結（$439）時接回來；後面是「12瓶」「700ml」這類就不接
_NUM = r"(\d[\d,]*(?:\s\d{1,3}(?![\d%.,]|\s*(?:瓶|入|支|罐|ml|ML|cl|l\b|L\b|年|度|公升|毫升)))?)"


def offer_price(text: str):
    """回傳 (價格, 幾瓶的價格)。「優惠價：$4380」→ (4380, None)；「優惠價12瓶：$3000元」→ (3000, 12)。"""
    m = re.search(r"優惠價\s*(?:(\d{1,3})\s*(?:瓶|入|支))?\s*[:：]?\s*\$?\s*" + _NUM, text)
    if not m:
        return None, None
    raw = m.group(2)
    if " " in raw and len(re.sub(r"\D", "", raw.split()[0])) >= 4 and not re.search(r",\d{1,2}$", raw.split()[0]):
        raw = raw.split()[0]      # 「$3000 112年…」：前面已是完整價格，後面是別的數字
    price = to_num(raw.replace(" ", ""))
    if not price or price < 10:
        return None, None
    return price, (int(m.group(1)) if m.group(1) else None)


def parse(c: dict, detail: str) -> Product | None:
    text = c["text"]
    name = c.get("name") or re.split(r"優惠價|\$", text)[0].strip()
    name = re.sub(r"\s*(詢問商品|加入詢價|歡迎詢價).*$", "", name).strip()
    # 商品卡上的「view」「see」按鈕文字（2026/12 網站改版後出現）
    name = re.sub(r"^(?:(?:view|see|more)\s+)+", "", name, flags=re.I).strip()
    if not name or BAD_NAME.search(name):
        return None
    price, qty, case_note = None, None, ""
    for src in (detail, text):
        price, qty = offer_price(src or "")
        if price:
            break
    if qty and qty > 1:
        # 「優惠價12瓶：$3000元」是整箱價：換算成每瓶，品名註明
        case_note = f"（{qty}瓶優惠 ${int(price):,}）"
        price = round(price / qty)
    list_price = None
    m = re.search(r"(?:建議售價|市價|原價|定價)\s*[:：]?\s*\$?\s*([\d,]{2,9})", detail or "")
    if m:
        list_price = to_num(m.group(1))
    lp, pp = (list_price, price) if (list_price and price and price < list_price) else (price or list_price, None)
    vol = None
    m = re.search(r"容量\s*[:：]\s*([\d.,]+\s*(?:ml|l|cl|公升|毫升))", detail or "", re.I)
    if m:
        vol = parse_volume(m.group(1))
    abv = None
    m = re.search(r"酒精(?:濃度)?\s*[:：]\s*(\d{1,2}(?:\.\d+)?)\s*%", detail or "")
    if m:
        abv = float(m.group(1))
    else:   # 沒有「酒精：」欄位時，看商品介紹文字裡有沒有「43% vol」「ABV 43%」「58度」這類明確寫法
        abv = parse_abv(detail or "", strict=True) or parse_abv(c.get("name") or "")
    # 品牌：品牌頁的名字，例如「美國勝駿馬酒廠 Sagamore」→ Sagamore
    bname = c.get("brand") or ""
    # 迷你酒分類下的「威士忌(小)」「高粱酒(組)」、連結文字「view」都不是品牌
    if re.search(r"^(威士忌|白蘭地|高粱酒|利口酒|龍舌蘭|蘭姆酒|伏特加|琴酒|清酒|燒酎|梅酒|葡萄酒|紅酒|白酒|香檳|啤酒|其他)\s*[(（]", bname) \
            or re.fullmatch(r"\W*(view|more|看更多|更多)\W*", bname, re.I):
        bname = ""
    if BAD_NAME.search(bname) or re.search(r"special offer|特惠|優惠|推薦", bname, re.I):
        bname = ""
    return Product(
        site=SITE, brand=brands.normalize(bname or None, name), name=name + case_note,
        volume_ml=vol or parse_volume(name), abv=abv, list_price=lp, promo_price=pp,
        currency="TWD", stock=None, image=c.get("img"), url=c["url"],
    )
