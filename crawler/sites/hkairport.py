"""香港 DUTY ZERO by cdf (https://www.dutyzero.com.hk/) — 香港機場免稅店的網上商店。

（原本的 hkairportshop.com 有阿里雲滑塊驗證，改抓這個網站。）
做法：從首頁選單找出各酒類分類頁（/showactivity/威士忌-11828 這種），
用瀏覽器逐頁打開、捲到底，抓商品卡；分類頁只放精選商品，所以再逛分類頁上連到的品牌頁（/brand/…）。卡片上依序是：品牌 / 品名 / SALE / HK$ 價格 / 原價。
"""
from __future__ import annotations

import re
from urllib.parse import quote, unquote

from ..common import Product, parse_volume, parse_abv, split_prices, to_num, log
from ..browser import (browser, open_page, scroll_and_more, extract_cards, extract_cards_by_price,
                       slow_scroll, stock_in, text_lines)
from .. import brands

SITE = "hk"
BASE = "https://www.dutyzero.com.hk/"
# 已知的分類頁；首頁上找到的其他 showactivity 分類也會一起抓
SEEDS = [BASE + "showactivity/" + quote("威士忌") + "-11828"]
CATEGORY_RE = r"dutyzero\.com\.hk/showactivity/"
PRODUCT_RE = r"dutyzero\.com\.hk/(item|product|goods|detail)s?/"
PRICE_JS = r"HK\$\s*[\d,]+"   # 一張商品卡有 1～2 個 HK$ 價格
SKIP_CATEGORY = re.compile(r"food|食品|toy|玩具|cigar|雪茄|cigarette|香煙", re.I)
# 網站上方選單的酒類分類（依連結文字找，不管網址長什麼樣子）
MENU_TEXT = re.compile(r"^(中國酒|葡萄酒|威士忌|干邑|白蘭地|香檳|香檳/起泡酒|起泡酒|氈酒|氈酒/其他酒類|其他酒類|烈酒|清酒|日本酒|啤酒)$")
JS_MENU = """(pat) => [...document.querySelectorAll('a[href]')]
  .filter(a => new RegExp(pat).test((a.innerText || '').trim()))
  .map(a => [(a.innerText || '').trim(), a.href.split('#')[0]])"""
MAX_PAGES = 300
# 分類頁上只放「精選品牌」的幾件商品，完整商品在各品牌頁（/brand/Moutai-27173），所以也要逛品牌頁
BRAND_RE = r"dutyzero\.com\.hk/brand/"
JS_BRANDS = """(pat) => [...document.querySelectorAll('a[href]')]
  .filter(a => new RegExp(pat).test(a.href))
  .map(a => [(a.innerText || '').trim(), a.href.split('#')[0].split('?')[0]])"""

JS_LINKS = """(pat) => [...new Set([...document.querySelectorAll('a[href]')]
  .map(a => a.href.split('#')[0]).filter(h => new RegExp(pat).test(h)))]"""


JS_MODE_ELEMS = r"""() => [...document.querySelectorAll('body *')]
  .filter(e => e.children.length <= 3 && /機場|市區|提貨|取貨|提取|購買方式|Airport|City/i.test(e.innerText || ''))
  .filter(e => (e.innerText || '').trim().length <= 40)
  .slice(0, 25)
  .map(e => ({tag: e.tagName, cls: String(e.className || '').slice(0, 80), text: (e.innerText || '').trim().replace(/\s+/g, ' '),
              html: e.outerHTML.slice(0, 300)}))"""

JS_STORAGE = r"""() => Object.fromEntries(Object.keys(localStorage).map(k => [k, String(localStorage.getItem(k)).slice(0, 200)]))"""


def switch_to_airport(page) -> bool:
    """DUTY ZERO 預設「市區購買」，改成「機場提貨」（價格與商品可能不同）。
    先記下頁面上相關的按鈕文字（放進 debug_samples），再試著點「機場」那個選項。"""
    from ..browser import SAMPLES
    try:
        before = page.evaluate(JS_MODE_ELEMS)
        SAMPLES["dutyzero mode before"] = before
        SAMPLES["dutyzero storage before"] = [page.evaluate(JS_STORAGE)]
        SAMPLES["dutyzero cookies before"] = [{c["name"]: c["value"][:80]} for c in page.context.cookies()]
        target = page.get_by_text(re.compile(r"機場(提貨|取貨|提取|自提)"), exact=False).first
        if target.count() == 0:
            target = page.get_by_text(re.compile(r"^\s*機場\s*$")).first
        if target.count() == 0:
            log.warning("hk 找不到「機場提貨」選項（相關元素見 debug_samples 的 dutyzero mode before）")
            return False
        target.click(timeout=5000)
        page.wait_for_timeout(2000)
        for label in ("確定", "確認", "OK", "是"):
            btn = page.get_by_role("button", name=re.compile(label))
            if btn.count():
                btn.first.click(timeout=3000)
                page.wait_for_timeout(1500)
                break
        SAMPLES["dutyzero mode after"] = page.evaluate(JS_MODE_ELEMS)
        SAMPLES["dutyzero storage after"] = [page.evaluate(JS_STORAGE)]
        SAMPLES["dutyzero cookies after"] = [{c["name"]: c["value"][:80]} for c in page.context.cookies()]
        log.info("hk 已點選「機場提貨」")
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("hk 切換機場提貨失敗：%s", e)
        return False


def crawl(limit: int | None = None) -> list[Product]:
    cards: dict[str, dict] = {}
    with browser() as ctx:
        home = open_page(ctx, BASE, wait_ms=3000)
        switch_to_airport(home)
        menu = home.evaluate(JS_MENU, MENU_TEXT.pattern)
        menu_urls = list(dict.fromkeys(u for _, u in menu if u.startswith("http")))
        log.info("hk 選單分類：%s", "、".join(f"{t}" for t, _ in menu[:12]) or "（沒找到）")
        from ..browser import SAMPLES
        SAMPLES.setdefault("dutyzero menu", []).extend([{"text": t, "url": u} for t, u in menu[:20]])
        # 先逛選單上的完整分類，再逛首頁上的活動頁
        queue = menu_urls + SEEDS + [u for u in home.evaluate(JS_LINKS, CATEGORY_RE)
                                     if not SKIP_CATEGORY.search(unquote(u)) and u not in menu_urls]
        for c in extract_cards(home, PRODUCT_RE):
            cards.setdefault(c["url"], c)
        home.close()
        seen = set()
        while queue and len(seen) < MAX_PAGES:
            u = queue.pop(0)
            if u in seen:
                continue
            seen.add(u)
            try:
                page = open_page(ctx, u, wait_ms=2500)
                slow_scroll(page)                       # 慢慢捲，讓圖片和後面的商品載入
                scroll_and_more(page, max_rounds=5)
                found = extract_cards(page, PRODUCT_RE) + extract_cards_by_price(page, PRICE_JS, BASE)
                for c in found:
                    key = c["url"] or _key(c["text"])
                    old = cards.get(key)
                    if not old or (c.get("img") and not old.get("img")):
                        cards[key] = c
                # 同一分類的分頁連結（?page=2 之類）
                for x in page.evaluate(JS_LINKS, r"dutyzero\.com\.hk/"):
                    same = x.split("?")[0] == u.split("?")[0] and x != u
                    if same and x not in seen and x not in queue and re.search(r"page|pageNo|p=", x, re.I):
                        queue.append(x)
                log.info("hk %s：%d 件", unquote(u)[-40:], len(found))
                # 只從酒類分類頁收品牌頁連結（品牌頁上的推薦品牌可能跑到食品去）
                if "/showactivity/" in u:
                    new = 0
                    for t, b in page.evaluate(JS_BRANDS, BRAND_RE):
                        if SKIP_CATEGORY.search(t) or SKIP_CATEGORY.search(unquote(b)):
                            continue
                        if b not in seen and b not in queue:
                            queue.append(b)
                            new += 1
                    if new:
                        log.info("hk   這頁新增 %d 個品牌頁", new)
                # 記下這頁上各種連結的格式（例如品牌頁），之後判斷要不要往下抓
                try:
                    pats = page.evaluate("""() => { const c = {}; for (const a of document.querySelectorAll('a[href]')) {
                        const h = a.href.split('#')[0]; if (!h.includes('dutyzero.com.hk')) continue;
                        const k = new URL(h).pathname.split('/').slice(0, 2).join('/');
                        (c[k] = c[k] || []).length < 3 && c[k].push([(a.innerText || '').trim().slice(0, 20), h]); }
                        return c; }""")
                    from ..browser import SAMPLES
                    if len(SAMPLES.setdefault("dutyzero links", [])) < 3:
                        SAMPLES["dutyzero links"].append({"page": unquote(u), "patterns": pats})
                except Exception:  # noqa: BLE001
                    pass
                page.close()
            except Exception as e:  # noqa: BLE001
                log.warning("hk 頁面失敗 %s: %s", u, e)
            if limit and len(cards) >= limit:
                break
    log.info("hk 開了 %d 頁（分類 %d、品牌 %d），共 %d 件", len(seen),
             sum("/brand/" not in x for x in seen), sum("/brand/" in x for x in seen), len(cards))
    out = [parse_card(c) for c in cards.values()]
    return [p for p in out if p.name][: limit or None]


def _key(text: str) -> str:
    """沒有商品網址時，用品名當作識別。"""
    lines = [ln for ln in text_lines(text) if not re.fullmatch(r"HK\$?|SALE|[\d,.]+", ln, re.I)]
    return "name:" + (max(lines, key=len) if lines else text[:80])


def prices(text: str) -> list[float]:
    """價格可能寫成「HK$\\n684」或「SALE\\n219\\nHK$338」：HK$ 後面的數字和單獨一行的數字都算。"""
    out = [to_num(m.group(1)) for m in re.finditer(r"HK\$\s*([\d,]+(?:\.\d+)?)", text)]
    for ln in text.splitlines():
        ln = ln.strip()
        if re.fullmatch(r"[\d,]+(?:\.\d+)?", ln):
            v = to_num(ln)
            if v and v >= 10:
                out.append(v)
    return [v for v in out if v]


def parse_card(c: dict) -> Product:
    text = c.get("text", "")
    lines = [ln for ln in text_lines(text) if not re.fullmatch(r"HK\$?|SALE|[\d,.]+", ln, re.I)]
    name = max(lines, key=len) if lines else (c.get("title") or "")
    # 品牌是品名前面那一行短的英文，例如 Masi / The Macallan
    idx = lines.index(name) if name in lines else len(lines)
    brand_line = next((ln for ln in reversed(lines[:idx]) if len(ln) <= 30), None)
    lp, pp = split_prices(prices(text))
    return Product(
        site=SITE,
        brand=brands.normalize(brand_line, name),
        name=name,
        volume_ml=parse_volume(name),
        abv=parse_abv(name),
        list_price=lp,
        promo_price=pp,
        currency="HKD",
        stock=stock_in(text),
        image=c.get("img") or None,
        url=c["url"] or None,
    )
