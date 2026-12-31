"""洋酒城 9city (https://www.9city.com.tw/)

列表頁只有會員價，所以做法是：
1. 從首頁和各酒類分類頁收集商品頁連結（/product/P… 或 product.php?pid_for_show=…）
2. 一頁一頁打開商品頁，抓 建議售價、會員特價、容量規格、酒精濃度、og:image
商品頁是一般 HTML，不需要瀏覽器。
"""
from __future__ import annotations

import re
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from datetime import date

from ..common import (Product, session, get, parse_volume, parse_abv, to_num, clean, abs_url, log,
                      previous_products, load_state, save_state, mark_abv_checked)
from .. import brands

SITE = "9city"
BASE = "https://www.9city.com.tw/"
START = [
    BASE,
    BASE + "index.php?type=1&arem=67",   # 威士忌
    BASE + "index.php?type=1&arem=97",   # 白蘭地
    BASE + "index.php?type=1&arem=98",   # 葡萄酒
    BASE + "index.php?type=1&arem=100",  # 調烈酒
]
PRODUCT_RE = re.compile(r"(/product/P\d+|product\.php\?pid_for_show=\d+)")
CATEGORY_RE = re.compile(r"category\.php\?[^\"'#]*arem=\d+[^\"'#]*")
MAX_CATEGORY_PAGES = 60
NOTE = ""   # 給狀態列看的說明
MAX_PRODUCTS = 2500   # 每次打開的商品頁上限（每頁約 1～2 秒，2500 頁約 1 小時）；其他的沿用上次資料，輪流更新


def _links(html: str, base: str) -> tuple[set[str], set[str]]:
    soup = BeautifulSoup(html, "html.parser")
    prods, cats = set(), set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if PRODUCT_RE.search(href):
            u = urljoin(base, href)
            u = re.sub(r"([?&])(promotion_product_sn|category_sn)=\d+&?", r"\1", u).rstrip("?&")
            prods.add(u)
        elif CATEGORY_RE.search(href):
            cats.add(urljoin(base, href))
    return prods, cats


class Fetcher:
    """先用 requests；被擋（403 等）就改用瀏覽器。"""
    def __init__(self):
        self.s = session()
        self.ctx = None
        self._cm = None
        self.use_browser = False

    def html(self, url: str, render: bool = False) -> str:
        """render=True：一定用瀏覽器打開並往下捲（分類頁的商品是 JavaScript 載入的）。"""
        if render:
            return self._browser_html(url, scroll=True)
        if not self.use_browser:
            try:
                return get(self.s, url, retries=2).text
            except Exception as e:  # noqa: BLE001
                log.warning("9city requests 失敗，改用瀏覽器：%s", e)
                self.use_browser = True
        return self._browser_html(url)

    def _browser_html(self, url: str, scroll: bool = False, retry: bool = True) -> str:
        if self.ctx is None:
            from ..browser import browser
            self._cm = browser()
            self.ctx = self._cm.__enter__()
        from ..browser import open_page, slow_scroll, scroll_and_more
        try:
            page = open_page(self.ctx, url, wait_ms=1500)
        except Exception as e:  # noqa: BLE001
            if not retry or "has been closed" not in str(e):
                raise
            log.warning("9city 瀏覽器被關閉，重新開啟再試一次")
            self.close()
            self.ctx = self._cm = None
            return self._browser_html(url, scroll, retry=False)
        try:
            if scroll:
                slow_scroll(page, max_steps=60)
                scroll_and_more(page, max_rounds=5)
            return page.content()
        finally:
            page.close()

    def close(self):
        if self._cm:
            try:
                self._cm.__exit__(None, None, None)
            except Exception:  # noqa: BLE001  瀏覽器已經自己關掉
                pass


def collect_links(s) -> list[str]:
    prods: set[str] = set()
    queue, seen = list(START), set()
    while queue and len(seen) < MAX_CATEGORY_PAGES:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        try:
            # 首頁用一般方式；分類頁用瀏覽器（商品列表是 JavaScript 載入的）
            html = s.html(url, render=(url != BASE))
        except Exception as e:  # noqa: BLE001
            log.warning("9city 分類頁失敗 %s: %s", url, e)
            continue
        p, c = _links(html, url)
        log.info("9city %s：商品連結 %d、分類連結 %d", url[-45:], len(p), len(c))
        prods |= p
        queue += [x for x in sorted(c) if x not in seen]
    return sorted(prods)


def sitemap_links(s) -> list[str]:
    """網站地圖 sitemap.xml 列出所有商品頁（分類頁只看得到一部分）。"""
    try:
        xml = s.html(BASE + "sitemap.xml")
    except Exception as e:  # noqa: BLE001
        log.warning("9city 網站地圖讀取失敗：%s", e)
        return []
    return sorted(set(re.findall(r"https?://www\.9city\.com\.tw/product/P\d+", xml)))


def _pid(url: str) -> str:
    m = re.search(r"/product/(P\d+)|pid_for_show=(\d+)", url)
    return (m.group(1) or m.group(2)) if m else url


def crawl(limit: int | None = None) -> list[Product]:
    s = Fetcher()
    try:
        cat_links = collect_links(s)
        map_links = sitemap_links(s)
        log.info("9city 分類頁找到 %d 個商品連結，網站地圖 %d 個（使用%s）",
                 len(cat_links), len(map_links), "瀏覽器" if s.use_browser else "requests")
        # 同一個商品可能有兩種網址：以 /product/P… 為準
        links = {}
        for u in map_links + cat_links:
            links.setdefault(_pid(u), u)
        if not links:
            raise RuntimeError("首頁、分類頁、網站地圖都找不到商品連結，網站結構可能改了")
        state = load_state(SITE)
        fetched = state.setdefault("fetched", {})
        on_shelf = {_pid(u) for u in cat_links}
        # 先開：沒開過的 → 分類頁上看得到的（在架上、價格較常變）→ 最久沒開的
        order = sorted(links, key=lambda pid: (pid in fetched, pid not in on_shelf, fetched.get(pid, ""), pid))
        todo = order[: (limit or MAX_PRODUCTS)]
        log.info("9city 共 %d 個商品，這次打開 %d 個（已開過 %d 個）", len(links), len(todo), len(fetched))
        global NOTE
        NOTE = f"網站地圖＋分類頁共 {len(links)} 個商品，這次開 {len(todo)} 個，之前已開過 {len(set(links) & set(fetched))} 個"
        today = date.today().isoformat()
        fresh: dict[str, Product] = {}
        fails, paused = 0, False
        for i, pid in enumerate(todo, 1):
            url = links[pid]
            if fails >= 10:
                if paused:
                    log.warning("9city 連續 %d 頁連不上，網站可能暫時擋了這台電腦，先停在這裡", fails)
                    break
                log.warning("9city 連續 %d 頁連不上，休息 5 分鐘再試", fails)
                time.sleep(300)
                paused, fails = True, 0
            if i % 50 == 0 or i == len(todo):
                log.info("9city 商品頁進度：%d / %d（已取得 %d 筆）", i, len(todo), len(fresh))
            try:
                p = parse_product(s.html(url), url)
            except Exception as e:  # noqa: BLE001
                fails += 1
                log.warning("9city 商品頁失敗 %s: %s", url, str(e)[:120])
                continue
            fails, paused = 0, False
            fetched[pid] = today
            if p:
                mark_abv_checked(p)
                fresh[pid] = p
        save_state(SITE, state)
        out = list(fresh.values())
        if not limit:
            for old in previous_products(SITE):
                pid = _pid(old.get("url") or "")
                if pid in links and pid not in fresh:
                    out.append(Product(**{k: v for k, v in old.items() if k in Product.__dataclass_fields__}))
        log.info("9city 這次新抓 %d 筆，合計 %d 筆", len(fresh), len(out))
        return out
    finally:
        s.close()


def main_part(flat: str, name: str) -> str:
    """只留主商品那一段。下方「立即詢價」之後是別的推薦酒（也寫會員價、濃度）：
    要詢價、沒標價的商品以前會誤抓到推薦酒的價格（麥卡倫 30 年變 926 元）。"""
    start = max(flat.rfind(name, 0, max(flat.find("容量規格"), flat.find("酒精濃度"), 0) or len(flat)), 0)
    m = re.search(r"回上一頁|立即詢價", flat[start:])
    return flat[start:start + m.start()] if m else flat[start:]


def _meta(soup, prop):
    t = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
    return t.get("content") if t else None


def parse_product(html: str, url: str) -> Product | None:
    soup = BeautifulSoup(html, "html.parser")
    title = _meta(soup, "og:title") or (soup.title.string if soup.title else "") or ""
    title = clean(re.split(r"[｜|]", title)[0])
    h1 = soup.find("h1")
    name = clean(h1.get_text()) if h1 else title
    if not name:
        return None
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    flat = main_part(clean(soup.get_text("\n")), name)

    def after(label_re):
        m = re.search(label_re + r"\s*[:：]?\s*(?:NT)?\$?\s*([\d,]+)", flat)
        return to_num(m.group(1)) if m else None

    list_price = after(r"建議售價")
    member = after(r"會員(?:特)?價")
    sale = after(r"(?:優惠|特惠|促銷)價")
    promo = member or sale
    if list_price is None and promo is not None:
        # 沒有建議售價時，唯一的價格當訂價
        list_price, promo = promo, None
    vol = None
    m = re.search(r"容量規格\s*[:：]?\s*([\d.,]+\s*(?:ml|ML|l|L|cl))", flat)
    if m:
        vol = parse_volume(m.group(1))
    m = re.search(r"酒精濃度[\s\S]{0,120}?(\d{1,2}(?:\.\d+)?)\s*%", flat)
    abv = float(m.group(1)) if m else parse_abv(flat)
    if re.search(r"已售完|售完|缺貨|補貨中", flat):
        stock = "缺貨"
    elif re.search(r"加入購物車|立即購買", flat):
        stock = "可訂購"
    else:
        stock = None
    canon = _meta(soup, "og:url") or url
    en = soup.find("h6")
    return Product(
        site=SITE,
        brand=brands.normalize(None, f"{name} {clean(en.get_text()) if en else ''}"),
        name=name,
        volume_ml=vol or parse_volume(name),
        abv=abv,
        list_price=list_price,
        promo_price=promo if promo != list_price else None,
        currency="TWD",
        stock=stock,
        image=abs_url(url, _meta(soup, "og:image")),
        url=canon,
    )
