"""香港 DUTY ZERO by cdf (https://www.dutyzero.com.hk/) — 香港機場免稅店的網上商店。

（原本的 hkairportshop.com 有阿里雲滑塊驗證，改抓這個網站。）
做法：從首頁選單找出各酒類分類頁（/showactivity/威士忌-11828 這種），
用瀏覽器逐頁打開、捲到底，抓商品卡；分類頁只放精選商品，所以再逛分類頁上連到的品牌頁（/brand/…）。卡片上依序是：品牌 / 品名 / SALE / HK$ 價格 / 原價。
"""
from __future__ import annotations

import json
import re
from urllib.parse import quote, unquote

from ..common import Product, parse_volume, parse_abv, split_prices, to_num, log, NO_ABV, clean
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
MAX_DETAILS = 400   # 每次最多打開的商品頁（約 4 秒一頁）；已有酒精濃度的沿用上次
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


JS_PICKUP = r"""() => { try { return JSON.parse(localStorage.getItem('airportPickupStorageInfo') || '{}') } catch (e) { return {} } }"""


def dismiss_dialogs(page) -> None:
    """機場預購網站會跳出「請注意，您正在瀏覽…線上預購系統」「選擇提貨點」：用 JavaScript 直接點按鈕關掉。"""
    for _ in range(4):
        try:
            clicked = page.evaluate("""() => {
              const want = /^(我知道了|知道了|確定|確認|同意|繼續|OK|出發層.*)$/;
              const els = [...document.querySelectorAll('button, .el-button, [class*=btn], [class*=button], div, span')]
                .filter(e => e.offsetParent !== null && want.test((e.innerText || '').trim()) && e.children.length <= 2);
              if (!els.length) return '';
              els[0].click(); return els[0].innerText.trim();
            }""")
        except Exception:  # noqa: BLE001
            return
        if not clicked:
            return
        log.info("hk 關掉提示視窗：%s", clicked)
        page.wait_for_timeout(1500)


def switch_to_airport(page) -> bool:
    """DUTY ZERO 預設「本地購買」，改成「機場提貨」。
    頁首有一個下拉選單（本地購買／機場提貨），滑鼠移上去才會展開；選好後網站記在
    localStorage 的 airportPickupStorageInfo（airportPickup: true）。"""
    from ..browser import SAMPLES
    try:
        if page.evaluate(JS_PICKUP).get("airportPickup"):
            return True
        item = page.locator("li.el-dropdown-menu__item", has_text="機場提貨").first
        # 找到這個選單的觸發按鈕（同一個 el-dropdown 裡的第一個元素），移上去讓選單展開
        triggers = page.locator(".el-dropdown").filter(has_text=re.compile("本地購買|機場提貨|市區"))
        if triggers.count() == 0:
            triggers = page.locator(".el-dropdown")
        for k in range(min(triggers.count(), 6)):
            t = triggers.nth(k)
            try:
                t.hover(timeout=3000)
                page.wait_for_timeout(600)
                if item.is_visible():
                    break
                t.click(timeout=3000)
                page.wait_for_timeout(600)
                if item.is_visible():
                    break
            except Exception:  # noqa: BLE001
                continue
        if item.is_visible():
            item.click(timeout=5000)
        else:   # 選單打不開：直接用 JavaScript 點那個選項
            page.evaluate("""() => { const li = [...document.querySelectorAll('li.el-dropdown-menu__item')]
                .find(x => (x.innerText || '').includes('機場提貨')); if (li) li.click(); }""")
        page.wait_for_timeout(2500)
        dismiss_dialogs(page)
        info = page.evaluate(JS_PICKUP)
        if "preorder." in page.url:
            info["airportPickup"] = True    # 已經在機場預購網站上
        SAMPLES["dutyzero pickup after"] = [{k: info.get(k) for k in ("airportPickup", "hasChooseAirportPick", "checkAirportType")}]
        SAMPLES["dutyzero mode after"] = page.evaluate(JS_MODE_ELEMS)[:8]
        if info.get("airportPickup"):
            log.info("hk 已切換成「機場提貨」")
            return True
        log.warning("hk 點了「機場提貨」但網站沒有記錄切換（airportPickup=%s）", info.get("airportPickup"))
        return False
    except Exception as e:  # noqa: BLE001
        log.warning("hk 切換機場提貨失敗：%s", e)
        return False


JS_TEXT = "() => document.body ? document.body.innerText : ''"


def detail_info(text: str) -> dict:
    """商品頁文字裡的酒精濃度、容量。"""
    from ..common import parse_abv as _abv
    out = {}
    m = re.search(r"(?:酒精濃度|酒精度|度數|ABV|Alcohol)\s*[:：]?\s*(\d{1,2}(?:\.\d+)?)\s*(?:%|度|°)?", text, re.I)
    if m and 3 <= float(m.group(1)) <= 75:
        out["abv"] = float(m.group(1))
    else:
        v = _abv(text, strict=True)
        if v:
            out["abv"] = v
    m = re.search(r"(?:容量|規格|淨含量)\s*[:：]?\s*([\d.,]+\s*(?:ml|毫升|l|升|cl))", text, re.I)
    if m:
        out["volume"] = parse_volume(m.group(1).replace("毫升", "ml").replace("升", "l"))
    return out


PREORDER = "https://preorder.dutyzero.com.hk/"


def visit_store(ctx, SAMPLES) -> None:
    """試探：商品頁上的「進店逛逛」（機場提貨店，商品數量 975）會到哪個網址、列出多少商品。"""
    try:
        pg = open_page(ctx, PREORDER + "item/p15919844", wait_ms=2500)
        link = pg.get_by_text("進店逛逛").first
        if link.count():
            link.click(timeout=5000)
            pg.wait_for_timeout(4000)
        SAMPLES["dutyzero store"] = [{"url": pg.url}]
        slow_scroll(pg)
        scroll_and_more(pg, max_rounds=8)
        n_links = pg.evaluate("() => document.querySelectorAll('a[href*=\"/item/\"]').length")
        SAMPLES["dutyzero store"].append({"items_after_scroll": n_links,
                                          "text": pg.evaluate("() => document.body.innerText")[:1500]})
        log.info("hk 機場店頁面 %s：%d 個商品連結", pg.url, n_links)
        pg.close()
    except Exception as e:  # noqa: BLE001
        log.warning("hk 機場店頁面試探失敗：%s", e)


JS_FETCH = """async ([url, method, body, headers]) => {
  const h = Object.assign(body ? {'content-type': 'application/json'} : {}, headers || {});
  const r = await fetch(url, {method, headers: h,
                              body: body ? JSON.stringify(body) : undefined, credentials: 'include'});
  return await r.json();
}"""
NAME_KEYS = ("title", "productName", "productTitle", "name", "sTitle", "prodName")
PIC_KEYS = ("mainPic", "pic", "picUrl", "mainPicUrl", "productPic", "imgUrl", "image")
LIQUOR_CATEGORY = 3003   # 酒類


def _first(d: dict, keys):
    for k in keys:
        v = d.get(k)
        if isinstance(v, list):
            v = v[0] if v else None
        if v:
            return v
    return None


def _items(obj):
    """回應裡含 productId 的那串商品。"""
    if isinstance(obj, dict):
        for v in obj.values():
            if isinstance(v, list) and v and isinstance(v[0], dict) and "productId" in v[0]:
                return v
        for v in obj.values():
            found = _items(v)
            if found:
                return found
    return []


def api_product(it: dict, desc: dict | None) -> Product | None:
    name = clean(str(_first(it, NAME_KEYS) or ""))
    if not name:
        return None
    props = {}
    for m in (desc or {}).get("moduleList") or []:
        for kv in m.get("propertyList") or []:
            props[str(kv.get("key"))] = str(kv.get("value") or "")
    price = it.get("price") or (it.get("catalogInfo") or {}).get("price")
    market = it.get("marketPrice") or it.get("originalPrice") or it.get("linePrice")
    lp, pp = (market, price) if (market and price and price < market) else (price, None)
    abv = None
    if props.get("酒精度"):
        m = re.search(r"\d{1,2}(?:\.\d+)?", props["酒精度"])
        abv = float(m.group(0)) if m else None
    abv = abv or parse_abv(name)
    vol = parse_volume((props.get("容量") or "").replace("毫升", "ml").replace("升", "l")) or parse_volume(name)
    brand_field = props.get("品牌") or None
    img = _first(it, PIC_KEYS)
    stock = it.get("stock")
    p = Product(
        site=SITE, brand=brands.normalize(brand_field, name), name=name, volume_ml=vol, abv=abv,
        list_price=float(lp) if lp else None, promo_price=float(pp) if pp else None, currency="HKD",
        stock=("缺貨" if it.get("showSaleOut") or stock == 0 else "有貨") if stock is not None else None,
        image=("https:" + img if str(img).startswith("//") else img) or None,
        url=PREORDER + "item/" + it["productId"],
    )
    if desc is not None and not abv:
        p.extra[NO_ABV] = 1
    return p


def api_crawl(ctx, searches: dict, limit=None) -> list[Product]:
    from ..browser import SAMPLES
    from ..common import previous_products
    pg = open_page(ctx, PREORDER, wait_ms=2000)
    url = PREORDER + "api/nodesearch/sqsearch"
    items: dict[str, dict] = {}
    first_headers = next(iter(searches.values()))[1]
    # GET 用同一組自訂標頭（例如登入憑證），不帶 content-type
    get_headers = {k: v for k, v in first_headers.items() if k.lower() not in ("content-type", "accept-encoding")}
    SAMPLES["dutyzero headers"] = [sorted(first_headers)]
    for pid, (body, headers) in searches.items():
        page_no, total = 1, None
        while True:
            req = dict(body, pageIndex=page_no, PageIndex=page_no, pageSize=50)
            data = pg.evaluate(JS_FETCH, [url, "POST", req, headers])
            got = _items(data)
            total = total or data.get("recordCount") or 0
            if page_no == 1 and "dutyzero api item" not in SAMPLES and got:
                SAMPLES["dutyzero api item"] = [json.dumps(got[0], ensure_ascii=False)[:2500]]
            for it in got:
                items.setdefault(it["productId"], it)
            if page_no == 1:
                part_seen = set()
            part_seen.update(it["productId"] for it in got)
            # 網站可能一頁最多只給 20～25 件：用實際拿到的件數判斷翻完了沒
            if not got or len(part_seen) >= total or page_no > 80:
                break
            page_no += 1
            pg.wait_for_timeout(600)
        log.info("hk 分類 %s：網站說有 %s 件，累計 %d 件", pid, total, len(items))
    liquor = [it for it in items.values() if it.get("masterCategoryId") in (None, LIQUOR_CATEGORY)]
    log.info("hk 商品列表共 %d 件，其中酒類 %d 件", len(items), len(liquor))
    prev = {p.get("url"): p for p in previous_products(SITE)}
    out = []
    for i, it in enumerate(liquor[: limit or None]):
        u = PREORDER + "item/" + it["productId"]
        pv = prev.get(u) or {}
        desc = None
        if not (pv.get("abv") or (pv.get("extra") or {}).get(NO_ABV)) or not pv.get("volume_ml"):
            try:
                desc = pg.evaluate(JS_FETCH, [PREORDER + "api/prod/sqproductdescextra?productid=" + it["productId"]
                                              + "&getRichText=true", "GET", None, get_headers])
                if not isinstance(desc, dict) or "moduleList" not in desc:
                    # 查詢失敗（不是「沒寫酒精度」）：記下回應，不要標成網站未標示
                    fails = SAMPLES.setdefault("dutyzero desc fail", [])
                    if len(fails) < 3:
                        fails.append(json.dumps(desc, ensure_ascii=False)[:600])
                    desc = None
                pg.wait_for_timeout(300)
            except Exception as e:  # noqa: BLE001
                log.warning("hk 商品參數失敗 %s: %s", it["productId"], e)
        p = api_product(it, desc)
        if not p:
            continue
        if desc is None:      # 沿用上次的酒精濃度、容量
            p.abv = p.abv or pv.get("abv")
            p.volume_ml = p.volume_ml or pv.get("volume_ml")
            if not p.abv and (pv.get("extra") or {}).get(NO_ABV):
                p.extra[NO_ABV] = 1
        out.append(p)
    pg.close()
    log.info("hk 用商品列表取得 %d 件（有酒精濃度 %d 件）", len(out), sum(1 for p in out if p.abv))
    return out


def crawl(limit: int | None = None) -> list[Product]:
    cards: dict[str, dict] = {}
    with browser() as ctx:
        from ..browser import SAMPLES
        xhr = SAMPLES.setdefault("dutyzero xhr", [])

        searches: dict = {}    # 分類頁背後的商品列表查詢：{partId: (請求內容, 標頭)}

        def on_resp(r):   # 記下網站背後的資料網址（找有沒有一次列出全部商品的 API）
            try:
                if "/api/nodesearch/sqsearch" in r.url and "preorder." in r.url and r.request.post_data:
                    body = json.loads(r.request.post_data)
                    pid = body.get("partId")
                    if pid and pid not in searches:
                        searches[pid] = (body, {k: v for k, v in r.request.headers.items()
                                                if k.lower() not in ("cookie", "content-length", "host")})
                ct = r.headers.get("content-type") or ""
                if r.request.resource_type in ("xhr", "fetch") and "json" in ct and len(xhr) < 40 \
                        and "preorder." in r.url and re.search(r"product|search|categ|item|activity|list", r.url, re.I) \
                        and not re.search(r"agreement|shophomepartdata|hotwords|floatinglist|dialoglist", r.url):
                    xhr.append({"url": r.url[:300], "method": r.request.method,
                                "post": (r.request.post_data or "")[:500], "body": r.text()[:900]})
            except Exception:  # noqa: BLE001
                pass
        ctx.on("response", on_resp)
        home = open_page(ctx, BASE, wait_ms=3000)
        switch_to_airport(home)
        # 機場預購網站本身就是「機場提貨」：不管上面切換成不成功，都直接到那邊抓
        home.goto(PREORDER, wait_until="domcontentloaded")
        home.wait_for_timeout(3000)
        dismiss_dialogs(home)
        airport = "preorder." in home.url
        log.info("hk 目前在%s", "機場預購網站（機場提貨）" if airport else "一般網站（本地購買）：" + home.url)
        if not airport:
            # 只要機場提貨（免稅）價：進不了機場預購網站就這次不更新，保留上次資料
            raise RuntimeError("進不了機場預購網站（preorder），為避免抓到本地購買價格，這次不更新")
        menu = home.evaluate(JS_MENU, MENU_TEXT.pattern)
        menu_urls = list(dict.fromkeys(u for _, u in menu if u.startswith("http")))
        log.info("hk 選單分類：%s", "、".join(f"{t}" for t, _ in menu[:12]) or "（沒找到）")
        from ..browser import SAMPLES
        SAMPLES.setdefault("dutyzero menu", []).extend([{"text": t, "url": u} for t, u in menu[:20]])
        # 先逛選單上的完整分類，再逛首頁上的活動頁
        seeds = [u for u in SEEDS if not airport or "preorder." in u]   # 機場提貨模式只逛 preorder 網站
        queue = menu_urls + seeds + [u for u in home.evaluate(JS_LINKS, CATEGORY_RE)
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
        # 商品頁：補酒精濃度（列表上沒有）
        details = 0
        from ..common import previous_products
        prev = {p.get("url"): p for p in previous_products(SITE)}
        todo = []
        for c in cards.values():
            if not c.get("url") or "/item/" not in c["url"]:
                continue
            pv = prev.get(c["url"]) or {}
            if pv.get("abv") or (pv.get("extra") or {}).get(NO_ABV):   # 上次已確認：沿用，不用再開
                c["detail"] = {"abv": pv.get("abv"), "volume": pv.get("volume_ml"), "checked": True}
            else:
                todo.append(c)
        for c in todo[: (limit or MAX_DETAILS)]:
            try:
                pg = open_page(ctx, c["url"], wait_ms=1500)
                txt = pg.evaluate(JS_TEXT)
                pg.close()
            except Exception as e:  # noqa: BLE001
                log.warning("hk 商品頁失敗 %s: %s", c["url"], e)
                continue
            c["detail"] = dict(detail_info(txt), checked=True)
            details += 1
            if details <= 2:
                from ..browser import SAMPLES
                SAMPLES.setdefault("dutyzero item", []).append({"url": c["url"], "text": txt[:1500]})
        log.info("hk 打開 %d 個商品頁，取得酒精濃度 %d 筆", details,
                 sum(1 for c in cards.values() if (c.get("detail") or {}).get("abv")))
        # 用網站自己的商品列表查詢，把每個分類的全部商品翻完（分類頁畫面只放一部分）
        api_products = []
        if airport and searches:
            try:
                api_products = api_crawl(ctx, searches, limit)
            except Exception as e:  # noqa: BLE001
                log.warning("hk 商品列表查詢失敗，改用頁面抓到的：%s", e)
        if len(api_products) > len(cards):
            return api_products
    log.info("hk 開了 %d 頁（分類 %d、品牌 %d），共 %d 件", len(seen),
             sum("/brand/" not in x for x in seen), sum("/brand/" in x for x in seen), len(cards))
    out = [parse_card(c) for c in cards.values()]
    # 只留機場預購網站（機場提貨、免稅）的商品；本地購買網站的商品價格不同
    return [p for p in out if p.name and "preorder." in (p.url or "")][: limit or None]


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
    p = Product(
        site=SITE,
        brand=brands.normalize(brand_line, name),
        name=name,
        volume_ml=parse_volume(name) or (c.get("detail") or {}).get("volume"),
        abv=parse_abv(name) or (c.get("detail") or {}).get("abv"),
        list_price=lp,
        promo_price=pp,
        currency="HKD",
        stock=stock_in(text),
        image=c.get("img") or None,
        url=c["url"] or None,
    )
    if (c.get("detail") or {}).get("checked") and not p.abv:
        p.extra[NO_ABV] = 1
    return p
