"""夏朵菸酒 Chateaux (https://www.chateaux.com.tw/)

做法：從首頁收集各分類頁（products.php?n=…&type_id=…&prolevel=…），
分類頁和首頁上的商品連結（products.php?type=detail&pro_id=…）逐一打開。
商品頁欄位：「廠牌 / Maquis」「容量 / 750ml」「含稅特惠價 / $2,200」「庫存 / OK 或數量」、商品圖。
雪茄、酒櫃、酒杯等周邊（products2.php、雪茄分類）不抓。
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..common import Product, session, get, parse_volume, parse_abv, to_num, clean, abs_url, log, sample
from .. import brands

SITE = "chateaux"
BASE = "https://www.chateaux.com.tw/"
DETAIL_RE = re.compile(r"products\.php\?type=detail&(?:amp;)?pro_id=(\d+)")
LIST_RE = re.compile(r"products\.php\?(?!type=detail)[^\"'#\s]*(type_id|page|p)=[^\"'#\s]*")
SKIP_LIST = re.compile(r"雪茄|cigar", re.I)
MAX_LIST_PAGES = 300
MAX_PRODUCTS = 3000


def _links(html: str, base: str):
    soup = BeautifulSoup(html, "html.parser")
    details, lists = {}, set()
    for a in soup.find_all("a", href=True):
        href = a["href"].replace("&amp;", "&")
        m = DETAIL_RE.search(href)
        if m:
            details[m.group(1)] = urljoin(base, href)
        elif LIST_RE.search(href) and not SKIP_LIST.search(a.get_text(" ")):
            lists.add(urljoin(base, href))
    return details, lists


def crawl(limit: int | None = None) -> list[Product]:
    s = session()
    details: dict[str, str] = {}
    queue, seen = [BASE], set()
    while queue and len(seen) < MAX_LIST_PAGES:
        u = queue.pop(0)
        if u in seen:
            continue
        seen.add(u)
        try:
            html = get(s, u, retries=2).text
        except Exception as e:  # noqa: BLE001
            log.warning("夏朵 列表頁失敗 %s：%s", u, e)
            continue
        d, l = _links(html, u)
        details.update(d)
        queue += sorted(x for x in l if x not in seen and x not in queue)
        if limit and len(details) >= limit:
            break
    log.info("夏朵 開了 %d 個列表頁，找到 %d 個商品", len(seen), len(details))
    if not details:
        raise RuntimeError("找不到任何商品連結")
    out = []
    todo = list(details.items())[: (limit or MAX_PRODUCTS)]
    for i, (pid, url) in enumerate(todo, 1):
        if i % 100 == 0:
            log.info("夏朵 商品頁進度 %d / %d", i, len(todo))
        try:
            p = parse_product(get(s, url, retries=2).text, url)
        except Exception as e:  # noqa: BLE001
            log.warning("夏朵 商品頁失敗 %s：%s", url, e)
            continue
        if p:
            out.append(p)
    return out


def _field(flat: str, label: str) -> str:
    """「廠牌 / Maquis」「容量 / 750ml」這種格式，取標籤後面那一段。"""
    m = re.search(label + r"\s*[/／:：]\s*(.{1,80}?)(?=\s+(?:產國|產區|年份|評分|廠牌|容量|含稅|特惠價|庫存|酒精|葡萄)|\s*$)", flat)
    return m.group(1).strip() if m else ""


def parse_product(html: str, url: str) -> Product | None:
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    flat = clean(soup.get_text(" "))
    sample(SITE, url, flat)
    h = soup.find(["h1", "h2", "h3"], string=True)
    og = soup.find("meta", attrs={"property": "og:title"})
    name = clean(h.get_text()) if h else ""
    if not name and og:
        name = clean(og.get("content"))
    if not name or len(name) < 2:
        return None
    brand_field = _field(flat, "廠牌")
    vol = parse_volume(_field(flat, "容量")) or parse_volume(name)
    price = None
    m = re.search(r"(?:含稅)?特惠價\s*[/／:：]?\s*\$?\s*([\d,]{2,9})", flat)
    if m:
        price = to_num(m.group(1))
    list_price = None
    m = re.search(r"(?:建議售價|原價|定價|市價)\s*[/／:：]?\s*\$?\s*([\d,]{2,9})", flat)
    if m:
        list_price = to_num(m.group(1))
    lp, pp = (list_price, price) if (list_price and price and price < list_price) else (price or list_price, None)
    st = _field(flat, "庫存")
    if re.fullmatch(r"\d+", st or ""):
        stock = "有貨" if int(st) > 0 else "缺貨"
    elif re.search(r"OK|有", st or "", re.I):
        stock = "有貨"
    elif re.search(r"缺|無|售完|0", st or ""):
        stock = "缺貨"
    else:
        stock = None
    img = None
    for im in soup.find_all("img", src=True):
        src = im["src"]
        if re.search(r"logo|icon|banner|btn|line|fb|qr", src, re.I):
            continue
        if re.search(r"(^|/)chateaux/|/upload|/product", src, re.I):
            img = abs_url(url, src.replace(" ", "%20"))
            break
    return Product(
        site=SITE, brand=brands.normalize(brand_field or None, name), name=name,
        volume_ml=vol, abv=parse_abv(_field(flat, "酒精") or name),
        list_price=lp, promo_price=pp, currency="TWD", stock=stock, image=img, url=url,
    )
