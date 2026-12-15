"""iCheers 愛酒窩 (https://www.icheers.tw/)

列表頁的商品是 JavaScript 載入的，但網站有公開的網站地圖（robots.txt 有列出），
裡面有每個商品頁的網址和最後更新日期。商品頁是一般 HTML，有：
  定價、酒窩價（網站售價）、容量、酒精濃度、庫存、og:image

商品有好幾萬個，所以「每天輪流抓一部分」：
- 每次最多抓 MAX_PER_RUN 個商品頁（約 1 秒一頁）
- 優先順序：沒抓過的 → 網站地圖顯示有更新的 → 最久沒抓的
- 沒輪到的商品沿用上次的資料
- 只抓葡萄酒（2026/12 使用者要求）：只讀葡萄酒的網站地圖（sitemap_Wine*.xml），
  網址也要是 iCheers 葡萄酒分類（/iCheers/Wine/WineDetail/…）；烈酒、清酒、啤酒都不抓、不放進網頁
robots.txt 禁止的內部資料介面（data lookups 等）不使用。
"""
from __future__ import annotations

import random
import re
import time
import xml.etree.ElementTree as ET
from datetime import date

from bs4 import BeautifulSoup

from ..common import (Product, session, get, parse_volume, parse_abv, to_num, clean, abs_url, log,
                      previous_products, mark_abv_checked, load_state, save_state, sample)
from .. import brands

SITE = "icheers"
BASE = "https://www.icheers.tw"
# 只抓葡萄酒（2026/12 使用者要求）
SITEMAPS = ["sitemap_Wine01.xml", "sitemap_Wine02.xml", "sitemap_Wine03.xml"]
NOTE = ""   # 給狀態列看的說明（網站地圖共幾個、這次開幾個）
MAX_PER_RUN = 2500   # 自己電腦跑：約 1.5 秒一頁，2500 頁約 1 小時；全部商品幾天內輪完
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
DETAIL_RE = re.compile(r"/iCheers/m?(Wine|Spirits|Sake|Beer)/WineDetail/wine_detail/(\d+)", re.I)


def is_wine(url: str | None) -> bool:
    """iCheers 自己的分類：網址是 /iCheers/Wine/（或手機版 /iCheers/mWine/）的才是葡萄酒。"""
    m = DETAIL_RE.search(url or "")
    return bool(m) and m.group(1).lower() == "wine"


def wine_only(products: list[dict]) -> list[dict]:
    """拿掉 iCheers 的非葡萄酒（舊資料、或還沒更新程式的電腦上傳的）。其他網站不動。"""
    return [p for p in products if p.get("site") != SITE or is_wine(p.get("url"))]


def sitemap_list(s) -> list[str]:
    """先讀總網站地圖（sitemap.xml）找出所有分地圖，讀不到再用內建清單。"""
    found = []
    try:
        root = ET.fromstring(get(s, f"{BASE}/sitemap.xml", retries=1).content)
        for loc in root.iter():
            if loc.tag.endswith("loc") and re.search(r"sitemap_\w+\.xml", loc.text or ""):
                found.append(re.search(r"sitemap_\w+\.xml", loc.text).group(0))
    except Exception as e:  # noqa: BLE001
        log.info("iCheers 讀不到總網站地圖（%s），用內建清單", e)
    # 只要葡萄酒的分地圖（烈酒 Spirits、清酒 Sake 等不抓）
    return sorted(n for n in dict.fromkeys(SITEMAPS + found) if re.match(r"sitemap_Wine", n, re.I))


def sitemap_urls(s) -> list[tuple[str, str, str, int]]:
    """回傳 [(商品編號, 網址, lastmod, 地圖順序)]。"""
    out, seen = [], set()
    for order, sm in enumerate(sitemap_list(s)):
        try:
            xml = get(s, f"{BASE}/{sm}").content
            root = ET.fromstring(xml)
        except Exception as e:  # noqa: BLE001
            log.warning("iCheers 網站地圖 %s 失敗：%s", sm, e)
            continue
        n = 0
        for u in root.findall("s:url", NS):
            loc = (u.findtext("s:loc", default="", namespaces=NS) or "").strip()
            m = DETAIL_RE.search(loc)
            if not m or not is_wine(loc) or m.group(2) in seen:
                continue
            seen.add(m.group(2))
            # 用電腦版網址（m 開頭的是手機版，內容相同）
            url = re.sub(r"/iCheers/m(Wine|Spirits|Sake|Beer)/", r"/iCheers/\1/", loc)
            out.append((m.group(2), url, (u.findtext("s:lastmod", default="", namespaces=NS) or "")[:10], order))
            n += 1
        log.info("iCheers %s：%d 個商品頁", sm, n)
    return out


DEAD_DAYS = 90   # 下架／沒標價的商品：90 天內不再打開（網站地圖顯示有更新就提早重看）


def pick(urls, state: dict, limit: int, today: str | None = None) -> list[tuple[str, str]]:
    """決定這次要抓哪些：沒抓過的（網站地圖上最近更新的優先，比較可能還在賣）→ 有更新的 → 最久沒抓的；
    下架、沒標價的商品跳過。"""
    from datetime import date as _date, timedelta
    fetched = state.get("fetched", {})
    dead = state.get("dead", {})
    cutoff = ((_date.fromisoformat(today) if today else _date.today()) - timedelta(days=DEAD_DAYS)).isoformat()

    def skip(pid, lastmod):
        d = dead.get(pid)
        return bool(d) and d > cutoff and not (lastmod and lastmod[:10] > d)

    def key(x):
        pid, _, lastmod, order = x
        last = fetched.get(pid)
        if last is None:
            return (0, order, _neg(lastmod), pid)
        if lastmod and lastmod > last:
            return (1, order, last, pid)
        return (2, last, order, pid)
    cand = [x for x in urls if not skip(x[0], x[2])]
    return [(pid, url) for pid, url, _, _ in sorted(cand, key=key)[:limit]]


def _neg(lastmod: str) -> str:
    """讓日期新的排前面（字串反轉排序）。"""
    return "".join(chr(0x7f - ord(c)) for c in (lastmod or "0000"))


def crawl(limit: int | None = None) -> list[Product]:
    s = session()
    urls = sitemap_urls(s)
    if not urls:
        raise RuntimeError("讀不到 iCheers 網站地圖")
    state = load_state(SITE)
    todo = pick(urls, state, limit or MAX_PER_RUN)
    log.info("iCheers 共 %d 個商品，這次抓 %d 個（已抓過 %d 個）", len(urls), len(todo), len(state.get("fetched", {})))
    global NOTE
    done = len({u[0] for u in urls} & set(state.get("fetched", {})))
    dead_n = len(state.get("dead", {}))
    NOTE = f"只抓葡萄酒；網站地圖共 {len(urls)} 個商品，這次開 {len(todo)} 個，之前已開過 {done} 個（其中下架或沒標價 {dead_n} 個，不放進網頁）"
    fresh: dict[str, Product] = {}
    gone: set[str] = set()
    today = date.today().isoformat()
    t0 = time.time()
    fails = 0          # 連續失敗次數：網站開始拒絕連線（被擋）時就停下來，不要一直打
    paused = False
    for i, (pid, url) in enumerate(todo, 1):
        if i % 100 == 0:
            log.info("iCheers 進度 %d / %d（%.0f 秒）", i, len(todo), time.time() - t0)
        if fails >= 10:
            if paused:
                log.warning("iCheers 連續 %d 頁連不上，網站可能暫時擋了這台電腦，先停在這裡（已抓的會保存，下次從沒抓的繼續）", fails)
                break
            log.warning("iCheers 連續 %d 頁連不上，休息 5 分鐘再試", fails)
            time.sleep(300)
            paused, fails = True, 0
        try:
            r = s.get(url, timeout=30)
            time.sleep(random.uniform(1.5, 3.0))    # 放慢一點，避免被擋
            if r.status_code >= 500:   # 網站有回應、只是那頁出錯（不算被擋）：第一次先跳過，連續 2 次都壞就當買不到
                err = state.setdefault("err", {})
                err[pid] = err.get(pid, 0) + 1
                if err[pid] >= 2:
                    gone.add(pid)
                    state.setdefault("fetched", {})[pid] = today
                    state.setdefault("dead", {})[pid] = today
                    err.pop(pid, None)
                log.info("iCheers 商品頁出錯（%s，第 %d 次）：%s", r.status_code, err.get(pid, 2), url)
                continue
            if r.status_code == 404:
                gone.add(pid)
                state.setdefault("fetched", {})[pid] = today   # 記下來，網站地圖沒更新前不再重試
                state.setdefault("dead", {})[pid] = today
                continue
            r.raise_for_status()
            p = parse_product(r.text, url)
        except Exception as e:  # noqa: BLE001
            fails += 1
            log.warning("iCheers 商品頁失敗 %s：%s", url, str(e)[:120])
            time.sleep(3)
            continue
        fails = 0
        paused = False
        state.setdefault("fetched", {})[pid] = today
        state.get("err", {}).pop(pid, None)
        if p and (p.list_price or p.promo_price):
            fresh[pid] = p
            state.setdefault("dead", {}).pop(pid, None)
        else:                 # 下架或沒標價（買不到）：不放進網頁，90 天內不再打開
            gone.add(pid)
            state.setdefault("dead", {})[pid] = today
    save_state(SITE, state)
    # 合併：這次抓到的 + 上次的（沒輪到的）；網站地圖已經沒有、或這次確認下架的拿掉
    alive = {pid for pid, *_ in urls} - gone
    out = list(fresh.values())
    for old in previous_products(SITE):
        m = DETAIL_RE.search(old.get("url") or "")
        if m and is_wine(old.get("url")) and m.group(2) in alive and m.group(2) not in fresh:
            if not (old.get("list_price") or old.get("promo_price")):    # 以前抓到但沒標價的：拿掉
                state.setdefault("dead", {}).setdefault(m.group(2), today)
                continue
            out.append(Product(**{k: v for k, v in old.items() if k in Product.__dataclass_fields__}))
    save_state(SITE, state)
    log.info("iCheers 這次新抓 %d 筆，合計 %d 筆", len(fresh), len(out))
    return out


SLOGAN = re.compile(r"\s*iCheers\s*愛酒窩.*$|\s*讓你窩在家就能享受.*$", re.I)
MAIN_END = re.compile(r"加價優惠商品|加購優惠|加購價|推薦商品|你可能也喜歡|相關商品|瀏覽紀錄")


def _meta(soup, prop):
    t = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
    return (t.get("content") or "").strip() if t else ""


def en_belongs(en: str, title: str) -> bool:
    """頁面上抓到的英文名要跟這瓶酒的標題對得上才算品牌。
    葡萄酒頁的選單裡有「Malvasia Fina, …」「R. López de Heredia - Viña Tondonia, …」，以前被當成每瓶酒的品牌。"""
    words = [w for w in re.findall(r"[A-Za-zÀ-ÿ]{3,}", en) if w.lower() not in ("the", "and", "des", "del")]
    low = title.lower()
    return bool(words) and any(w.lower() in low for w in words)


def parse_product(html: str, url: str) -> Product | None:
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    text = soup.get_text("\n")
    flat = clean(text)
    sample(SITE, url, flat)
    title = _meta(soup, "og:title") or (soup.title.get_text() if soup.title else "")
    title = clean(re.split(r"\s[|｜\-–]\s|｜", title)[0])
    title = SLOGAN.sub("", title).strip()
    h1 = soup.find(["h1", "h2"])
    zh = clean(h1.get_text()) if h1 else ""
    name = SLOGAN.sub("", zh or title).strip()
    if not name:
        return None
    # 英文名：「Johnnie Walker, "XR" Aged 21 Years …」逗號前是品牌
    en = ""
    m = re.search(r"\n\s*([A-Z][A-Za-zÀ-ÿ'’&.\- ]{2,60}),\s*[\"“A-Za-z0-9]", text)
    if m and en_belongs(m.group(1).strip(), title + " " + name):
        en = m.group(1).strip()
    if en and en.lower() not in name.lower():
        full_name = f"{name} / {en}" if len(name) < 60 else name
    else:
        full_name = name
    # 頁面下方的「加價優惠商品」「推薦商品」是別的酒：價格、容量、濃度只看前面主商品那段
    #（主商品沒標價時，以前會誤抓到加購酒的「定價 $1,240」）
    start = max(flat.find(name[:12]), 0)          # 從商品名稱之後找（避免選單上的「推薦商品」）
    end = MAIN_END.search(flat, start)
    if end:
        flat = flat[:end.start()]
    # 價格：定價 $2,900 / 酒窩價 $ 2,298（只取主商品那一段，加購價不算）
    list_price = _price_after(flat, r"定價")
    own = _price_after(flat, r"酒窩價")
    if list_price and own and own < list_price:
        lp, pp = list_price, own
    else:
        lp, pp = (own or list_price), None
    if not lp:
        # 預購商品：頁面上沒有「定價／酒窩價」，價格只寫在網頁摘要「有庫存；預購優惠價$2,490」
        desc = _meta(soup, "description") or _meta(soup, "og:description")
        m = re.search(r"(?:預購優惠價|優惠價|酒窩價|特價|售價|預購價)\s*[:：]?\s*\$\s*([\d,]{2,9})", desc)
        if m:
            lp = to_num(m.group(1))
    vol = None
    m = re.search(r"(\d{2,4})\s*ml\b", flat, re.I)
    if m:
        vol = float(m.group(1))
    abv = None
    m = re.search(r"酒精濃度\s*[:：]?\s*(\d{1,2}(?:\.\d+)?)\s*%", flat)
    if m:
        abv = float(m.group(1))
    desc = _meta(soup, "description")
    stock = "有貨" if re.search(r"有庫存|現貨", desc + flat[:3000]) else ("缺貨" if re.search(r"缺貨|售完|無庫存|補貨中", desc + flat[:3000]) else None)
    brand_hint = en or None
    brand = brands.normalize(brand_hint, name)
    if "/Wine/" in url:            # 葡萄酒：品牌用酒莊
        brand = brands.wine_producer(name, brand)
    p = Product(
        site=SITE, brand=brand, name=full_name,
        volume_ml=vol or parse_volume(name), abv=abv or parse_abv(name) or parse_abv(flat, strict=True),
        list_price=lp, promo_price=pp, currency="TWD", stock=stock,
        image=abs_url(url, _meta(soup, "og:image")) or None, url=url,
    )
    mark_abv_checked(p)
    return p


def _price_after(flat: str, label: str):
    m = re.search(label + r"\s*[:：]?\s*(?:NT)?\$?\s*\$?\s*([\d,]{2,9})", flat)
    return to_num(m.group(1)) if m else None
