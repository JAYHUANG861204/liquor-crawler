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
from urllib.parse import urljoin, unquote

from bs4 import BeautifulSoup

from ..common import Product, session, get, parse_volume, to_num, clean, abs_url, log, sample
from .. import brands

SITE = "wine0222"
BASE = "https://www.wine0222.com/"
SKIP_CAT = re.compile(r"氣泡水|sparklingwater|無酒精|Non-Alcoholic|Merchandise|周邊", re.I)
MAX_PAGES = 400
MAX_DETAILS = 3000


def _soup(s, url):
    return BeautifulSoup(get(s, url, retries=2).text, "html.parser")


def brand_pages(s) -> dict[str, str]:
    """{品牌頁網址: 品牌名稱}"""
    out = {}
    for n in range(1, 60):
        url = f"{BASE}products_cata/all/{n}.htm"
        try:
            soup = _soup(s, url)
        except Exception as e:  # noqa: BLE001
            log.warning("wine0222 品牌列表 %s 失敗：%s", url, e)
            break
        found = 0
        for a in soup.find_all("a", href=True):
            href = urljoin(url, a["href"])
            if "/products/" in href and not SKIP_CAT.search(unquote(href)):
                key = re.sub(r"/\d+\.htm$", "/1.htm", href)
                if key not in out:
                    out[key] = clean(a.get_text(" ")) or (a.find("img") or {}).get("alt", "")
                    found += 1
        if not found:
            break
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
    out = []
    for i, c in enumerate(list(cards.values())[: (limit or MAX_DETAILS)], 1):
        if i % 100 == 0:
            log.info("wine0222 商品頁進度 %d / %d", i, min(len(cards), limit or MAX_DETAILS))
        detail = ""
        try:
            soup = _soup(s, c["url"])
            for t in soup(["script", "style"]):
                t.decompose()
            detail = clean(soup.get_text(" "))
            og = soup.find("meta", attrs={"property": "og:image"})
            if og and og.get("content"):
                c["img"] = abs_url(c["url"], og["content"])
            h = soup.find(["h1", "h2", "h3"])
            if h and clean(h.get_text()):
                c["name"] = clean(h.get_text())
        except Exception as e:  # noqa: BLE001
            log.warning("wine0222 商品頁失敗 %s：%s", c["url"], e)
        sample(SITE, c["url"], detail or c["text"])
        p = parse(c, detail)
        if p:
            out.append(p)
    return out


def parse(c: dict, detail: str) -> Product | None:
    text = c["text"]
    name = c.get("name") or re.split(r"優惠價|\$", text)[0].strip()
    name = re.sub(r"\s*(詢問商品|加入詢價|歡迎詢價).*$", "", name).strip()
    if not name:
        return None
    price = None
    for src in (detail, text):
        m = re.search(r"優惠價\s*[:：]?\s*\$?\s*([\d,]{2,9})", src or "")
        if m:
            price = to_num(m.group(1))
            break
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
    # 品牌：品牌頁的名字，例如「美國勝駿馬酒廠 Sagamore」→ Sagamore
    bname = c.get("brand") or ""
    return Product(
        site=SITE, brand=brands.normalize(bname or None, name), name=name,
        volume_ml=vol or parse_volume(name), abv=abv, list_price=lp, promo_price=pp,
        currency="TWD", stock=None, image=c.get("img"), url=c["url"],
    )
