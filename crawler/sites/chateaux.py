"""夏朵菸酒 Chateaux (https://www.chateaux.com.tw/)

商品超過一萬個，所以分兩層：
1. 列表頁（首頁 + 各分類頁）：每個商品連結的文字就是完整品名（含年份），同一列有價格和庫存
   → 每次都全部更新，價格、庫存都是最新的
2. 商品頁：補廠牌、容量、圖片 → 每天輪流打開 MAX_DETAILS 個，沒輪到的沿用上次抓到的內容
雪茄等周邊不抓。
"""
from __future__ import annotations

import os
import re
import time
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..common import (Product, session, get, parse_volume, parse_abv, to_num, clean, abs_url, log, sample,
                      previous_products, load_state, save_state)
from .. import brands

SITE = "chateaux"
BASE = "https://www.chateaux.com.tw/"
DETAIL_RE = re.compile(r"products\.php\?type=detail&(?:amp;)?pro_id=(\d+)")
LIST_RE = re.compile(r"products\.php\?(?!type=detail)[^\"'#\s]*(type_id|page|p)=[^\"'#\s]*")
SKIP_LIST = re.compile(r"雪茄|cigar", re.I)
MAX_LIST_PAGES = 400
MAX_DETAILS = int(os.environ.get("CHATEAUX_DETAILS") or 2000)   # 每天打開的商品頁數（輪流；約 45 分鐘）；一次補齊時可用環境變數加大
BAD_NAME = re.compile(r"夏朵菸酒|股份有限公司|產品報價|產品介紹|首頁|more|詳細|^\$?[\d,]+$", re.I)


def _row_of(a):
    """商品連結所在的那一列（表格的 tr，或包住它的卡片）。"""
    el = a
    for _ in range(6):
        if el.parent is None:
            break
        el = el.parent
        if el.name in ("tr", "li") or (el.name == "div" and "$" in el.get_text()):
            return el
    return a.parent or a


def parse_list(html: str, base: str):
    """回傳 ({pro_id: 列表上的資料}, {分類頁網址})。"""
    soup = BeautifulSoup(html, "html.parser")
    items, lists = {}, set()
    for a in soup.find_all("a", href=True):
        href = a["href"].replace("&amp;", "&")
        m = DETAIL_RE.search(href)
        if m:
            pid = m.group(1)
            raw = clean(a.get_text(" "))
            name, price, stock = split_link_text(raw)
            row = clean(_row_of(a).get_text(" "))[:1500]
            cur = items.setdefault(pid, {"url": urljoin(base, href), "name": "", "row": "", "price": None, "stock": None})
            if name and not BAD_NAME.search(name) and len(name) > len(cur["name"]):
                cur["name"] = name
            cur["price"] = cur.get("price") or price
            cur["stock"] = cur.get("stock") or stock
            if len(row) > len(cur["row"]):
                cur["row"] = row
        elif LIST_RE.search(href) and not SKIP_LIST.search(a.get_text(" ")):
            lists.add(urljoin(base, href))
    return items, lists


def split_link_text(raw: str):
    """「Léoville Las-Cases 拉斯卡斯堡 2018 $8900 (庫存67)」→ (品名, 價格, 庫存)。"""
    m = re.search(r"\s*\$\s*([\d,]{2,9})", raw)
    price = to_num(m.group(1)) if m else None
    name = raw[:m.start()].strip() if m else raw.strip()
    stock = None
    k = re.search(r"庫存\s*[:：]?\s*(\d+)", raw)
    if k:
        stock = "有貨" if int(k.group(1)) > 0 else "缺貨"
    elif re.search(r"缺貨|售完|已售罄", raw):
        stock = "缺貨"
    return name, price, stock


def row_fields(row: str) -> dict:
    """列表每一列：「種類 產區 Pauillac 年份 2003 品名 … 容量 750ml 庫存 6 現金價 14,400 評分 WA: 91」。"""
    out = {}
    m = re.search(r"年份\s*[:：]?\s*((?:19|20)\d{2}|N\.?V\.?)(?![\d])", row, re.I)
    if m:
        out["vintage"] = m.group(1).upper().replace(".", "") if not m.group(1)[0].isdigit() else m.group(1)
    m = re.search(r"廠牌\s*[:：/]?\s*(.{1,60}?)\s+(?=產區|年份|品名)", row)
    if m:
        out["brand"] = m.group(1).strip()
    m = re.search(r"容量\s*[:：]?\s*([\d.,]+\s*(?:ml|cl|l|公升|毫升))", row, re.I)
    if m:
        out["volume"] = parse_volume(m.group(1))
    m = re.search(r"現金價\s*[:：]?\s*\$?\s*([\d,]{2,9})", row)
    if m:
        out["price"] = to_num(m.group(1))
    m = re.search(r"庫存\s*[:：]?\s*(OK|\d+)", row, re.I)
    if m:
        out["stock"] = "有貨" if m.group(1).upper() == "OK" or int(m.group(1)) > 0 else "缺貨"
    return out


def with_vintage(name: str, vintage: str | None) -> str:
    """同一款酒不同年份價格差很多，品名要帶年份才分得出來。"""
    if not vintage or re.search(r"(?<!\d)" + re.escape(vintage) + r"(?!\d)", name, re.I):
        return name
    return f"{name} {vintage}"


def _row_price_stock(row: str, name: str):
    rest = row.replace(name, " ") if name else row
    prices = [to_num(x) for x in re.findall(r"\$\s*([\d,]{2,9})", rest)]
    prices = [p for p in prices if p]
    stock = None
    nums = re.findall(r"(?<![\d$,])(\d{1,5})(?![\d,])", re.sub(r"\$\s*[\d,]+", " ", rest))
    if re.search(r"\bOK\b", rest, re.I):
        stock = "有貨"
    elif nums:
        stock = "有貨" if int(nums[-1]) > 0 else "缺貨"
    return (max(prices) if prices else None), stock


def crawl(limit: int | None = None) -> list[Product]:
    s = session()
    items: dict[str, dict] = {}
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
        found, lists = parse_list(html, u)
        for pid, it in found.items():
            cur = items.setdefault(pid, it)
            if len(it["name"]) > len(cur["name"]):
                cur["name"] = it["name"]
            if len(it["row"]) > len(cur["row"]):
                cur["row"] = it["row"]
        queue += sorted(x for x in lists if x not in seen and x not in queue)
    log.info("夏朵 開了 %d 個列表頁，找到 %d 個商品", len(seen), len(items))
    if not items:
        raise RuntimeError("找不到任何商品連結")

    # 上次商品頁抓到的廠牌 / 容量 / 圖片（沒輪到的商品沿用）
    prev = {}
    for p in previous_products(SITE):
        m = DETAIL_RE.search(p.get("url") or "")
        if m:
            prev[m.group(1)] = p
    state = load_state(SITE)
    fetched = state.setdefault("fetched", {})
    # 先開：從沒開過的 → 上次資料裡沒有圖的 → 最久沒更新的
    def need(pid):  # 上次資料不完整（沒有圖、圖是借的、沒記到廠牌欄）→ 先開
        pv = prev.get(pid) or {}
        ex = pv.get("extra") or {}
        return bool(pv.get("image")) and not ex.get("image_borrowed") and "brand_field" in ex
    order = sorted(items, key=lambda pid: (pid in fetched, need(pid), fetched.get(pid, ""), -int(pid)))
    todo = set(order[: (limit or MAX_DETAILS)])
    log.info("夏朵 這次打開 %d 個商品頁（其餘沿用上次）", len(todo))
    today = date.today().isoformat()
    out, n = [], 0
    for pid, it in items.items():
        if limit and len(out) >= limit:
            break
        detail = None
        if pid in todo:
            n += 1
            if n % 100 == 0:
                log.info("夏朵 商品頁進度 %d / %d", n, len(todo))
            try:
                detail = parse_detail(get(s, it["url"], retries=2).text, it["url"])
                fetched[pid] = today
            except Exception as e:  # noqa: BLE001
                log.warning("夏朵 商品頁失敗 %s：%s", it["url"], e)
        p = build(it, detail, prev.get(pid))
        if p:
            out.append(p)
    save_state(SITE, state)
    # 有些年份網站沒放圖：借同一款酒（品名相同、只差年份）其他年份的酒標圖
    by_base = {}
    for p in out:
        if p.image:
            by_base.setdefault(_base(p.name), p.image)
    borrowed = 0
    for p in out:
        if not p.image and _base(p.name) in by_base:
            p.image = by_base[_base(p.name)]
            p.extra["image_borrowed"] = 1
            borrowed += 1
    if borrowed:
        log.info("夏朵 %d 筆沒有圖，借用同款酒其他年份的圖", borrowed)
    return out


def _base(name: str) -> str:
    return re.sub(r"\s*(?:(?:19|20)\d{2}|NV)\s*$", "", name, flags=re.I).strip().lower()


def build(it: dict, detail: dict | None, prev: dict | None) -> Product | None:
    name = it.get("name") or (detail or {}).get("name") or (prev or {}).get("name")
    if not name or BAD_NAME.search(name):
        return None
    rf = row_fields(it.get("row", ""))
    vintage = rf.get("vintage") or (detail or {}).get("vintage")
    name = with_vintage(name, vintage)
    price, stock = it.get("price") or rf.get("price"), it.get("stock") or rf.get("stock")
    if price is None:
        # 分類頁是表格時，價格在同一列的其他格：取品名後面第一個 $ 金額
        row = it.get("row", "")
        i = row.find(name)
        rp, rs = _row_price_stock(row[i + len(name):i + len(name) + 120] if i >= 0 else row[:200], "")
        price, stock = rp, stock or rs
    d = detail or {}
    pv = prev or {}
    price = price or d.get("price") or pv.get("list_price")
    stock = stock or d.get("stock") or pv.get("stock")
    pv_extra = pv.get("extra") or {}
    # 廠牌：商品頁 → 列表的廠牌欄 → 上次商品頁記下的 → 從品名猜
    # 有網站給的廠牌時只拿廠牌欄去對照（不再拿品名對中文表：「高登查理曼」是 Corton，不是 Gordon's）
    if detail is not None:
        brand_field = d.get("brand") or rf.get("brand") or ""
    else:
        brand_field = rf.get("brand") or pv_extra.get("brand_field")
    if brand_field:
        brand = brands.normalize(brand_field, "")
    elif brand_field is None and pv.get("brand"):
        brand = pv["brand"]
    else:
        brand = brands.normalize(None, name)
    extra = {"brand_field": brand_field} if brand_field is not None else {}
    if vintage:
        extra["vintage"] = vintage
    image = d.get("image") or (None if pv_extra.get("image_borrowed") else pv.get("image"))
    return Product(
        site=SITE, brand=brand, name=name,
        volume_ml=d.get("volume") or rf.get("volume") or pv.get("volume_ml") or parse_volume(name),
        abv=d.get("abv") or pv.get("abv"),
        list_price=price, promo_price=None, currency="TWD", stock=stock,
        image=image, url=it["url"], extra=extra,
    )


def _field(flat: str, label: str) -> str:
    """「廠牌 / Maquis」「容量 / 750ml」這種格式，取標籤後面那一段。"""
    m = re.search(label + r"\s*[/／:：]\s*(.{1,80}?)(?=\s+(?:產國|產區|年份|評分|廠牌|容量|含稅|特惠價|庫存|酒精|葡萄)|\s*$)", flat)
    return m.group(1).strip() if m else ""


def parse_detail(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    flat = clean(soup.get_text(" "))
    sample(SITE, url, flat)
    name = ""
    for h in soup.find_all(["h1", "h2", "h3", "h4"]):
        t = clean(h.get_text(" "))
        if t and not BAD_NAME.search(t) and len(t) >= 3:
            name = t
            break
    price = None
    m = re.search(r"(?:含稅)?特惠價\s*[/／:：]?\s*\$?\s*([\d,]{2,9})", flat)
    if m:
        price = to_num(m.group(1))
    st = _field(flat, "庫存")
    if re.fullmatch(r"\d+", st or ""):
        stock = "有貨" if int(st) > 0 else "缺貨"
    elif re.search(r"OK|有", st or "", re.I):
        stock = "有貨"
    elif re.search(r"缺|無|售完", st or ""):
        stock = "缺貨"
    else:
        stock = None
    img = None
    for im in soup.find_all("img", src=True):
        src = im["src"].strip()
        if not re.search(r"\.(jpe?g|png|gif|webp)(\?|$)", src, re.I):   # 沒有圖檔的商品 src 只寫 "chateaux/"
            continue
        if re.search(r"logo|icon|banner|btn|line|fb|qr", src, re.I):
            continue
        if re.search(r"(^|/)chateaux/|/upload|/product", src, re.I):
            img = abs_url(url, src.replace(" ", "%20"))
            break
    return {"name": name, "brand": _field(flat, "廠牌"), "volume": parse_volume(_field(flat, "容量")),
            "abv": parse_abv(_field(flat, "酒精")), "vintage": _field(flat, "年份") or None, "price": price, "stock": stock, "image": img}
