"""酒條通 609 (https://www.609.com.tw/)

分類頁的商品是 JavaScript 載入的，用瀏覽器打開各分類頁，抓商品卡。
商品頁網址格式：/Product/{編號}
品名裡通常有容量（例如「…調和威士忌1000ml」），酒精濃度列表上沒有。
"""
from __future__ import annotations

import re
from urllib.parse import quote

from ..common import Product, parse_volume, parse_abv, split_prices, log, mark_abv_checked, carry_abv
from ..browser import pick_name as _pick_name, browser, open_page, scroll_and_more, extract_cards, prices_in, stock_in, text_lines
from .. import brands

SITE = "609"
BASE = "https://www.609.com.tw"
CATEGORIES = ["威士忌", "白蘭地", "葡萄酒", "香檳氣泡酒", "清酒", "調酒"]
PRODUCT_RE = r"609\.com\.tw/Product/\d+"


def urls() -> list[str]:
    return [BASE + "/"] + [f"{BASE}/Country/{quote(c)}" for c in CATEGORIES] + [f"{BASE}/ProductList/{quote('果實酒')}"]


# 分類頁上的品牌/國別連結（例如 /ProductList/麥卡倫），逐一打開才看得到商品
LIST_RE = r"609\.com\.tw/(ProductList|Country|Area|Brand|Product/List|Search)[/?]"
MAX_PAGES = 250

JS_LINKS = """(pat) => [...new Set([...document.querySelectorAll('a[href]')]
  .map(a => a.href.split('#')[0]).filter(h => new RegExp(pat).test(h)))]"""


def diagnose() -> list[Product]:
    """記錄商品清單頁背後呼叫的資料網址與回應（找一次列出全部商品的方法），回傳上次的資料不變。"""
    import os
    from ..browser import SAMPLES
    from ..common import previous_products
    rec = SAMPLES.setdefault("609 diag", [])

    def on_resp(r):
        try:
            if "609.com.tw" in r.url and r.request.resource_type in ("xhr", "fetch", "document") and len(rec) < 40:
                rec.append({"url": r.url[:250], "type": r.request.resource_type, "method": r.request.method,
                            "post": (r.request.post_data or "")[:300], "status": r.status,
                            "ct": r.headers.get("content-type", ""), "body": r.text()[:1500]})
        except Exception:  # noqa: BLE001
            pass
    with browser() as ctx:
        ctx.on("response", on_resp)
        for u in [f"{BASE}/ProductList/{quote('麥卡倫')}", f"{BASE}/Country/11", f"{BASE}/ProductList/1101"]:
            try:
                page = open_page(ctx, u, wait_ms=3000)
                n = page.evaluate("() => document.querySelectorAll('a[href*=\"/Product/\"]').length")
                forms = page.evaluate("""() => [...document.querySelectorAll('form')].map(f => ({action: f.action, method: f.method,
                    fields: [...f.elements].map(e => [e.name, e.type, e.value, e.tagName === 'SELECT' ? e.options.length : null])}))""")
                pager = page.evaluate("""() => [...document.querySelectorAll('a[href]')].map(a => a.href)
                    .filter(h => /page|Page|p=|PageIndex/.test(h)).slice(0, 15)""")
                SAMPLES.setdefault("609 pages", []).append({"url": u, "product_links": n, "forms": forms, "pager": pager})
                page.close()
            except Exception as e:  # noqa: BLE001
                log.warning("609 診斷失敗 %s: %s", u, e)
    return [Product(**{k: v for k, v in o.items() if k in Product.__dataclass_fields__}) for o in previous_products(SITE)]


def parse_part_html(html: str) -> list[dict]:
    """/Parts/PartQuery/<品牌> 回傳的 HTML：每個 .card 是一件商品（品名在 h6，連結 /Product/編號）。"""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for card in soup.select(".card"):
        a = card.find("a", href=re.compile(r"/Product/\d+"))
        if not a:
            continue
        img = card.find("img")
        h = card.find(["h6", "h5", "h4"])
        src = (img.get("data-src") or img.get("src")) if img else None
        out.append({
            "url": BASE + re.search(r"/Product/\d+", a["href"]).group(0),
            "title": h.get_text(" ", strip=True) if h else "",
            "text": card.get_text("\n", strip=True),
            "img": (BASE + src if src and src.startswith("/") else src),
        })
    return out


def crawl_api(limit: int | None = None) -> dict[str, dict]:
    """用網站自己的清單：種類 → 國別 → 品牌 → 每個品牌的全部商品（不用瀏覽器、不會漏頁）。"""
    import json as _json
    from ..common import session, get
    s = session()
    s.headers["X-Requested-With"] = "XMLHttpRequest"

    def lst(path, arg=""):
        return _json.loads(get(s, f"{BASE}/Parts/{path}?id={quote(arg)}", retries=2).text)
    kinds = [k for k in lst("GetKindList") if not re.search(r"礦泉水", k)]
    brands_seen: list[str] = []
    for k in kinds:
        for c in lst("GetCountryList", k):
            for b in lst("GetBrandList", c):
                if b and b not in brands_seen:
                    brands_seen.append(b)
    log.info("609 網站清單：%d 種類、%d 個品牌", len(kinds), len(brands_seen))
    cards: dict[str, dict] = {}
    for i, b in enumerate(brands_seen, 1):
        try:
            html = get(s, f"{BASE}/Parts/PartQuery/{quote(b)}", retries=2).text
            if i <= 2:
                from ..browser import SAMPLES
                SAMPLES.setdefault("609 part", []).append({"brand": b, "html": html[:3000]})
            for c in parse_part_html(html):
                c["brand"] = b          # 網站自己的品牌分類
                cards.setdefault(c["url"], c)
        except Exception as e:  # noqa: BLE001
            log.warning("609 品牌 %s 失敗：%s", b, e)
        if i % 100 == 0:
            log.info("609 品牌進度 %d / %d，累計 %d 件", i, len(brands_seen), len(cards))
        if limit and len(cards) >= limit:
            break
    log.info("609 用網站清單找到 %d 件", len(cards))
    return cards


def crawl(limit: int | None = None) -> list[Product]:
    import os
    if "609" in (os.environ.get("DIAG") or "").split(","):
        return diagnose()
    try:
        api_cards = crawl_api(limit)
    except Exception as e:  # noqa: BLE001
        log.warning("609 網站清單失敗，改用瀏覽器逛頁面：%s", e)
        api_cards = {}
    if len(api_cards) >= 300:
        out = [parse_card(c) for c in api_cards.values()]
        out = [p for p in out if p.name]
        if limit:
            out = out[:limit]
        add_details(out, limit)
        return out
    cards: dict[str, dict] = {}
    queue, seen = urls(), set()
    from ..browser import SAMPLES
    xhr = SAMPLES.setdefault("609 xhr", [])

    def on_resp(r):   # 記下網頁背後呼叫的資料網址（找有沒有一次列出全部商品的 API）
        try:
            if r.request.resource_type in ("xhr", "fetch") and len(xhr) < 40:
                body = r.text()[:300] if "json" in (r.headers.get("content-type") or "") else ""
                xhr.append({"url": r.url, "method": r.request.method, "post": (r.request.post_data or "")[:200],
                            "status": r.status, "body": body})
        except Exception:  # noqa: BLE001
            pass
    with browser() as ctx:
        ctx.on("response", on_resp)
        while queue and len(seen) < MAX_PAGES:
            u = queue.pop(0)
            if u in seen:
                continue
            seen.add(u)
            try:
                page = open_page(ctx, u, wait_ms=1500)
                scroll_and_more(page, max_rounds=6)
                for c in extract_cards(page, PRODUCT_RE):
                    cards.setdefault(c["url"], c)
                queue += [x for x in page.evaluate(JS_LINKS, LIST_RE) if x not in seen and x not in queue]
                page.close()
            except Exception as e:  # noqa: BLE001
                log.warning("609 頁面失敗 %s: %s", u, e)
            if limit and len(cards) >= limit:
                break
    log.info("609 開了 %d 頁，找到 %d 件", len(seen), len(cards))
    out = [parse_card(c) for c in cards.values()]
    out = [p for p in out if p.name]
    if limit:
        out = out[:limit]
    add_details(out, limit)
    return out


MAX_DETAILS = 600   # 每天打開的商品頁（補酒精濃度、容量；約 1.7 秒一頁）；沒有酒精濃度的優先，其他沿用上次的


def detail_info(html: str) -> dict:
    """商品頁規格表：「酒精濃度 | 產地 | 容量」下一列「48% | 日本 | 500ml」。"""
    from bs4 import BeautifulSoup
    text = BeautifulSoup(html, "html.parser").get_text(" ")
    text = re.sub(r"\s+", " ", text)
    out = {}
    m = re.search(r"酒精濃度[\s|｜]*(?:產地[\s|｜]*)?(?:容量[\s|｜]*)?(\d{1,2}(?:\.\d+)?)\s*%", text)
    if m:
        out["abv"] = float(m.group(1))
    else:   # 規格表沒寫：看商品介紹文字裡的明確寫法
        v = parse_abv(text, strict=True)
        if v:
            out["abv"] = v
    m = re.search(r"容量.{0,40}?(?<![\d.])(\d[\d,.]*\s*(?:ml|ML|mL|l|L|cl))\b", text)
    if m:
        out["volume"] = parse_volume(m.group(1))
    return out


def add_details(products: list[Product], limit: int | None) -> None:
    from datetime import date
    from ..common import session, get, previous_products, load_state, save_state
    prev = {p.get("url"): p for p in previous_products(SITE)}
    state = load_state(SITE)
    fetched = state.setdefault("fetched", {})
    order = sorted(products, key=lambda p: (bool(prev.get(p.url, {}).get("abv")), p.url in fetched, fetched.get(p.url, "")))
    todo = order[: (limit or MAX_DETAILS)]
    s = session()
    got = 0
    for i, p in enumerate(todo, 1):
        try:
            info = detail_info(get(s, p.url, retries=2).text)
        except Exception as e:  # noqa: BLE001
            log.warning("609 商品頁失敗 %s: %s", p.url, e)
            continue
        fetched[p.url] = date.today().isoformat()
        p.extra["_checked"] = 1
        if info.get("abv"):
            p.abv = info["abv"]
            got += 1
        if info.get("volume") and not p.volume_ml:
            p.volume_ml = info["volume"]
        if i % 100 == 0:
            log.info("609 商品頁進度 %d / %d", i, len(todo))
    for p in products:
        if p.extra.pop("_checked", None):
            mark_abv_checked(p)
        else:            # 這次沒輪到的：沿用上次商品頁的酒精濃度
            carry_abv(p, prev.get(p.url, {}))
    save_state(SITE, state)
    log.info("609 打開 %d 個商品頁，取得酒精濃度 %d 筆；全部有酒精濃度 %d / %d 筆",
             len(todo), got, sum(1 for p in products if p.abv), len(products))


def parse_card(c: dict) -> Product:
    text = c.get("text", "")
    lines = text_lines(text)
    name = _pick_name(c.get("title") or "", lines)
    lp, pp = split_prices(prices_in(text))
    return Product(
        site=SITE,
        brand=brands.normalize(c.get("brand"), name) if c.get("brand") else brands.normalize(None, name),
        extra={"brand_field": c["brand"]} if c.get("brand") else {},
        name=name,
        volume_ml=parse_volume(name),
        abv=parse_abv(text),
        list_price=lp,
        promo_price=pp,
        currency="TWD",
        stock=stock_in(text),
        image=c.get("img") or None,
        url=c["url"],
    )
