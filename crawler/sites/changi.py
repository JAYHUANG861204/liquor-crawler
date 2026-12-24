"""iShopChangi 新加坡樟宜機場 (https://www.ishopchangi.com/) — 酒類分類頁。

分類頁一次顯示 48 件，下面有「LOAD MORE」按鈕，需要用瀏覽器一直按。
商品頁網址格式：/en/product/{slug}-mp{編號}
標題裡通常就有容量和濃度，例如「Blue Label 1000ML 40%」。
"""
from __future__ import annotations

import re
import time

from ..common import Product, parse_volume, parse_abv, split_prices, log, mark_abv_checked, carry_abv
from ..browser import browser, open_page, scroll_and_more, extract_cards, prices_in, stock_in, text_lines
from .. import brands

SITE = "changi"
# 一律用「Traveller」（出入境旅客免稅價，Shop Tax-Free Anytime, Anywhere）
# 判斷模式看頁首分頁（見 JS_TAB_MODE），不要看商品連結：頁首廣告連結常帶 NONTRAVELLER
URL = ("https://www.ishopchangi.com/en/category/wine-and-spirits"
       "?cagCollectionPoint=HOMEDELIVERYTRAVELLER,ARRIVAL,DEPARTURE")
PRODUCT_RE = r"ishopchangi\.com/.*/product/.+-mp\d+"
MAX_LOAD_MORE = 25  # 48 x 25 ≈ 1200 件


JS_PROBE = r"""() => ({
  url: location.href,
  toggles: [...document.querySelectorAll('button, div, span, a, label')]
    .filter(e => /^(Non-)?Traveller$/i.test((e.innerText || '').trim()) && e.children.length <= 2).slice(0, 6)
    .map(e => ({text: e.innerText.trim(), tag: e.tagName, cls: String(e.className || '').slice(0, 120),
                parentCls: String(e.parentElement && e.parentElement.className || '').slice(0, 120)})),
  cards: [...document.querySelectorAll('a[href*="/product/"]')].slice(0, 6)
    .map(a => ({href: a.href.slice(0, 200), text: (a.closest('[class*=card], li, article, div') || a).innerText.replace(/\s+/g, ' ').slice(0, 160)})),
  storage: Object.keys(localStorage).filter(k => /mode|travel|collect|cag/i.test(k))
    .map(k => [k, String(localStorage.getItem(k)).slice(0, 200)])
})"""


def diagnose() -> list[Product]:
    """記錄 Traveller / Non-Traveller 切換前後的商品價格與連結，判斷怎麼穩定切到 Traveller。資料不變。"""
    from ..browser import SAMPLES
    from ..common import previous_products
    rec = SAMPLES.setdefault("changi diag", [])
    with browser() as ctx:
        for u in [URL, "https://www.ishopchangi.com/en/category/wine-and-spirits"]:
            page = open_page(ctx, u, wait_ms=5000)
            rec.append({"step": "open " + u[-40:], **page.evaluate(JS_PROBE)})
            for label in ("Traveller", "Non-Traveller", "Traveller"):
                try:
                    el = page.locator("button, div, span").filter(has_text=re.compile(rf"^\s*{label}\s*$")).first
                    el.click(timeout=5000)
                    page.wait_for_timeout(4000)
                    rec.append({"step": "click " + label, **page.evaluate(JS_PROBE)})
                except Exception as e:  # noqa: BLE001
                    rec.append({"step": "click " + label, "error": str(e)[:200]})
            page.close()
    return [Product(**{k: v for k, v in o.items() if k in Product.__dataclass_fields__}) for o in previous_products(SITE)]


def blocked_text(title: str, text: str) -> bool:
    return bool(re.search(r"request could not be satisfied|request blocked|403 ERROR|access denied", f"{title} {text[:600]}", re.I))


def is_blocked(page) -> bool:
    try:
        return blocked_text(page.title(), page.evaluate("() => document.body ? document.body.innerText : ''"))
    except Exception:  # noqa: BLE001
        return False


def crawl(limit: int | None = None) -> list[Product]:
    import os
    if "changi" in (os.environ.get("DIAG") or "").split(","):
        return diagnose()
    with browser() as ctx:
        page = open_page(ctx, URL, wait_ms=4000)
        if is_blocked(page):          # 2026/12/23：網站回 403 Request blocked，等 5 分鐘只再試一次，不硬闖
            log.warning("changi 被網站拒絕連線（403），5 分鐘後再試一次")
            page.close()
            time.sleep(300)
            page = open_page(ctx, URL, wait_ms=4000)
            if is_blocked(page):
                raise RuntimeError("網站暫時拒絕連線（403），下次排程再試")
        ensure_traveller(page)
        rounds = MAX_LOAD_MORE if not limit else max(1, limit // 48 + 1)
        scroll_and_more(page, max_rounds=rounds)
        cards = extract_cards(page, PRODUCT_RE)
    out = [parse_card(c) for c in cards]
    out = [p for p in out if p.name]
    for p in out:
        p.url = traveller_url(p.url)
    fix_shared_images(out)
    check_prices(out)
    out = out[:limit] if limit else out
    add_abv(out, limit)
    return out


JS_MODE = r"""() => [...document.querySelectorAll('button, label, a, [role=tab], [role=switch], [role=radio], span, div')]
  .filter(e => /^(Non-)?Traveller$/i.test((e.innerText || '').trim()) && e.children.length <= 2)
  .slice(0, 6).map(e => ({text: e.innerText.trim(), tag: e.tagName, cls: String(e.className || '').slice(0, 80),
                          pressed: e.getAttribute('aria-pressed') || e.getAttribute('aria-checked') || e.getAttribute('aria-selected')}))"""


# 目前網站：選中的分頁是 DIV、沒選中的是 BUTTON；Traveller 時網址含 cmode=tr 與 HOMEDELIVERYTRAVELLER
JS_TAB_MODE = r"""() => { const b = [...document.querySelectorAll('button')].map(x => (x.innerText || '').trim());
  if (b.includes('Non-Traveller')) return 'traveller'; if (b.includes('Traveller')) return 'non';
  const u = location.href; if (/HOMEDELIVERYNONTRAVELLER|cmode=nt/i.test(u)) return 'non';
  if (/cmode=tr|HOMEDELIVERYTRAVELLER/i.test(u)) return 'traveller'; return ''; }"""


JS_LINK_MODE = r"""() => { const a = [...document.querySelectorAll('a[href*="/product/"]')].map(x => x.href)
  .find(h => /p_collection=/.test(h)); if (!a) return ''; return /NONTRAVELLER/i.test(a) ? 'non' : 'traveller'; }"""


def check_prices(out) -> None:
    """跟上次（免稅）資料比價：同一商品價格普遍貴 20% 以上，代表抓到含稅價，不採用。"""
    import statistics
    from ..common import previous_products
    old = {o.get("name"): (o.get("promo_price") or o.get("list_price")) for o in previous_products(SITE)}
    r = []
    for p in out:
        a, b = old.get(p.name), (p.promo_price or p.list_price)
        if a and b:
            r.append(b / a)
    if len(r) >= 30:
        med = statistics.median(r)
        log.info("changi 跟上次比價：%d 件，中位數比例 %.2f", len(r), med)
        if med > 1.2:
            raise RuntimeError(f"價格普遍比上次免稅價貴 {round((med-1)*100)}%，疑似抓到含稅價")


def ensure_traveller(page) -> None:
    """確定是 Traveller（免稅）模式。看商品連結裡的 p_collection：含 NONTRAVELLER 就是含稅宅配模式。
    頁首的 Traveller 是一個切換開關（點一下就換到另一邊），所以只有在模式不對時才點。"""
    from ..browser import SAMPLES
    try:
        mode = page.evaluate(JS_TAB_MODE)
        tried = []
        for _ in range(2):
            if mode != "non":
                break
            # 點「Traveller」那一邊（不是 Non-Traveller 按鈕）
            btn = page.locator("button").filter(has_text=re.compile(r"^\s*Traveller\s*$")).first
            btn.click(timeout=5000)
            page.wait_for_timeout(4000)
            mode = page.evaluate(JS_TAB_MODE)
            tried.append(mode)
        SAMPLES["changi mode"] = [{"mode": mode, "tried": tried, "url": page.url}]
        if mode == "non":
            raise RuntimeError("網站一直是 Non-Traveller（含稅）模式，切不回 Traveller")
        log.info("changi 模式：%s", "Traveller（免稅）" if mode == "traveller" else "看不出來（網址已帶 Traveller 參數）")
    except RuntimeError:
        raise
    except Exception as e:  # noqa: BLE001
        log.warning("changi 檢查 Traveller 模式失敗：%s", e)


def traveller_url(url: str | None) -> str | None:
    """商品網址統一成 Traveller 版本（p_collection 換成 Traveller 的收貨方式）。"""
    if not url:
        return url
    base = url.split("?")[0]
    return base + "?p_collection=HOMEDELIVERYTRAVELLER,ARRIVAL,DEPARTURE"


MAX_DETAILS = 300   # 每次最多打開的商品頁（列表沒有酒精濃度的才開；已確認的沿用）
ABV_RE = re.compile(r"Alcohol\s*(?:percentage|content|%|by volume)?\s*[:：]?\s*(\d{1,2}(?:\.\d+)?)\s*%?", re.I)


def page_abv(text: str):
    """商品頁「Product details」裡的「Alcohol percentage:40」。"""
    m = ABV_RE.search(text or "")
    if m and 3 <= float(m.group(1)) <= 75:
        return float(m.group(1))
    return None


def add_abv(products, limit=None) -> None:
    from ..common import previous_products, session, get
    from ..browser import SAMPLES
    prev = {p.get("url", "").split("?")[0]: p for p in previous_products(SITE)}
    todo = []
    for p in products:
        if p.abv:
            continue
        old = prev.get((p.url or "").split("?")[0]) or {}
        carry_abv(p, old)
        if not p.abv and not p.extra.get("no_abv") and p.url:
            todo.append(p)
    todo = todo[: (limit or MAX_DETAILS)]
    if not todo:
        return
    s = session()
    got = 0
    use_browser = False
    ctx_mgr = None
    page = None
    for i, p in enumerate(todo):
        text = ""
        if not use_browser:
            try:
                text = get(s, p.url, retries=1).text
            except Exception as e:  # noqa: BLE001
                log.info("changi 商品頁用 requests 失敗（%s），改用瀏覽器", e)
            if i == 0 and not re.search(r"Alcohol", text, re.I):
                use_browser = True     # 網頁要跑 JavaScript 才有內容
        if use_browser:
            try:
                if page is None:
                    ctx_mgr = browser()
                    ctx = ctx_mgr.__enter__()
                    page = ctx.new_page()
                page.goto(p.url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(2500)
                text = page.evaluate("() => document.body.innerText")
            except Exception as e:  # noqa: BLE001
                log.warning("changi 商品頁失敗 %s: %s", p.url, e)
                continue
        if i < 2:
            m = re.search(r"Alcohol", text, re.I)
            SAMPLES.setdefault("changi item", []).append({"url": p.url, "browser": use_browser,
                                                          "near": text[max(0, m.start() - 200): m.end() + 200] if m else text[:300]})
        p.abv = page_abv(text)
        mark_abv_checked(p)
        got += bool(p.abv)
    if ctx_mgr:
        ctx_mgr.__exit__(None, None, None)
    log.info("changi 打開 %d 個商品頁，取得酒精濃度 %d 筆", len(todo), got)


def _slug_words(url: str) -> set[str]:
    """樟宜圖檔名：mp00088855-1-courvoisier-1726818310663 → {"courvoisier"}"""
    m = re.search(r"mp\d+-\d+-([a-z0-9-]+?)-\d{10,}", url or "", re.I)
    return {w for w in (m.group(1).lower().split("-") if m else []) if len(w) >= 3}


def fix_shared_images(products) -> int:
    """有些商品卡沒有自己的圖，會抓到隔壁商品的圖（Martell 配到波爾多紅酒的圖）。
    同一張圖被不同商品共用時：圖檔名的字出現在品名裡的那個才是主人，其他人的圖拿掉；分不出來就全部拿掉。"""
    from collections import defaultdict
    groups = defaultdict(list)
    for p in products:
        if p.image:
            groups[p.image].append(p)
    removed = 0
    for img, ps in groups.items():
        if len({p.name.lower() for p in ps}) < 2:
            continue
        words = _slug_words(img)
        for p in ps:
            if not words or not any(w in p.name.lower() for w in words):
                p.image = None
                removed += 1
    return removed


def _name_from_slug(url: str) -> str:
    m = re.search(r"/product/(.+?)-mp\d+", url)
    return re.sub(r"\s+", " ", m.group(1).replace("-", " ")).strip().title() if m else ""


def parse_card(c: dict) -> Product:
    text = c.get("text", "")
    lines = text_lines(text)              # 已去掉 Giftwrap / Exclusive / Buy 2 Get… 這類標籤
    slug_name = _name_from_slug(c["url"])
    # 品名：卡片上最長的那行（通常是「品牌 + 品名 + 容量 + 濃度」全大寫）
    name = max(lines, key=len) if lines else slug_name
    if len(name) < 12 and len(slug_name) > len(name):
        name = slug_name
    # 品牌：品名開頭的那個短行，例如 PENFOLDS / PENFOLDS BIN 407…
    brand_line = next((ln for ln in lines if ln != name and len(ln) <= 30 and name.upper().startswith(ln.upper())), None)
    if not brand_line and lines and len(lines[0]) <= 30 and lines[0] != name:
        brand_line = lines[0]
    full = f"{name} {slug_name.replace(' ', ' ')}"
    # Changi 的價格一定是「S$123.45」兩位小數；其他數字（年份、省下的金額）不算
    ps = [float(x.replace(",", "")) for x in re.findall(r"S\$\s*([\d,]+\.\d{2})", text)]
    ps = [v for v, m in zip(ps, re.finditer(r"S\$\s*[\d,]+\.\d{2}", text))
          if not re.search(r"(save|off|less)\W{0,3}$", text[max(0, m.start() - 10):m.start()], re.I)]
    lp, pp = split_prices(ps or prices_in(text))
    brand = brands.normalize(brand_line, name)
    return Product(
        site=SITE,
        brand=brand.title() if brand.isupper() else brand,
        name=name,
        volume_ml=parse_volume(full),
        abv=parse_abv(name) or _abv_from_slug(c["url"]),
        list_price=lp,
        promo_price=pp,
        currency="SGD",
        stock=stock_in(text),
        image=c.get("img") or None,
        url=c["url"].split("#")[0],
    )


def _abv_from_slug(url: str):
    # 網址像 …-700ml-43--mp00888861 → 43%；…-12-5--750ml → 12.5%
    m = re.search(r"-(\d{1,2})(?:-(\d))?--", url)
    if not m:
        return None
    v = float(m.group(1) + ("." + m.group(2) if m.group(2) else ""))
    return v if 3 <= v <= 75 else None
