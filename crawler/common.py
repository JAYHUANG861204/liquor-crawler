"""共用工具：商品資料格式、HTTP 連線、文字解析。"""
from __future__ import annotations

import re
import time
import random
import logging
from dataclasses import dataclass, asdict, field
from typing import Optional

import requests

log = logging.getLogger("crawler")

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


@dataclass
class Product:
    site: str                      # 網站代號，例如 my9
    brand: str                     # 品牌（英文為主）
    name: str                      # 品名
    volume_ml: Optional[float] = None
    abv: Optional[float] = None    # 酒精濃度 %
    list_price: Optional[float] = None   # 訂價 / 原價 / 建議售價
    promo_price: Optional[float] = None  # 促銷價 / 會員價 / 特價
    currency: str = "TWD"
    stock: Optional[str] = None    # 庫存文字，例如 有貨 / Selling Fast / 缺貨
    image: Optional[str] = None    # 圖片網址
    url: Optional[str] = None      # 商品頁網址
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        if not d["extra"]:
            d.pop("extra")
        return d


# ---------- HTTP ----------

def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": UA,
        "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
    })
    return s


def get(s: requests.Session, url: str, *, retries: int = 3, **kw) -> requests.Response:
    """GET，失敗自動重試，每次請求之間隨機停一下，避免對網站造成負擔。
    網站回 429（太多請求）或 503：照網站說的時間（Retry-After）或 30、60、120… 秒後再試，最多 5 次。"""
    last = None
    busy = 0
    i = 0
    while i < retries or (busy and busy <= 5):
        try:
            time.sleep(random.uniform(0.8, 1.8))
            r = s.get(url, timeout=30, **kw)
            if r.status_code in (429, 503) and busy < 5:
                busy += 1
                wait = r.headers.get("Retry-After")
                wait = int(wait) if wait and wait.isdigit() else 30 * 2 ** (busy - 1)
                wait = min(wait, 300)
                log.warning("網站說請求太多（%s），等 %d 秒再試（第 %d 次）：%s", r.status_code, wait, busy, url)
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r
        except Exception as e:  # noqa: BLE001
            last = e
            i += 1
            log.warning("GET 失敗 (%s/%s) %s: %s", i, retries, url, e)
            if i >= retries:
                break
            time.sleep(2 * i)
    raise last if last else RuntimeError(f"一直被網站拒絕（請求太多）：{url}")


# ---------- 文字解析 ----------

_NUM = r"(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?"


def to_num(text) -> Optional[float]:
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    m = re.search(_NUM, str(text))
    if not m:
        return None
    v = m.group(1).replace(",", "")
    if m.group(2):
        v += "." + m.group(2)
    try:
        return float(v)
    except ValueError:
        return None


def parse_volume(text: str) -> Optional[float]:
    """從文字找容量，回傳 ml。支援 700ml、1L、1.75 L、70cl、2 x 1000ml。"""
    if not text:
        return None
    t = text.replace("ＭＬ", "ml").replace("ｍｌ", "ml")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(ml|毫升)\b", t, re.I) or re.search(r"(\d+(?:\.\d+)?)\s*(ml|毫升)", t, re.I)
    if m:
        return float(m.group(1))
    m = re.search(r"(\d+(?:\.\d+)?)\s*cl\b", t, re.I)
    if m:
        return float(m.group(1)) * 10
    m = re.search(r"(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*(l|lt|ltr|公升)\b", t, re.I) or re.search(r"(\d+(?:\.\d+)?)\s*公升", t)
    if m:
        return float(m.group(1)) * 1000
    return None


def parse_abv(text: str, strict: bool = False) -> Optional[float]:
    """從文字找酒精濃度 %。strict=True 時只認「酒精濃度 / ABV / %vol」這類明確寫法（給長篇商品描述用）。"""
    if not text:
        return None
    m = re.search(r"(?:酒精濃度|酒精度數?|酒精含量|ABV|alc\.?)\s*(?:[:：]|為|是|約)?\s*(\d{1,2}(?:\.\d+)?)\s*(?:%|度)", text, re.I)
    if m:
        return float(m.group(1))
    m = re.search(r"(\d{1,2}(?:\.\d+)?)\s*%\s*(?:vol|abv|alc)", text, re.I)
    if m:
        return float(m.group(1))
    # 中式寫法「53度」「52°」（排除「精米…度」「溫度」「角度」）
    m = re.search(r"(?<![\d.])(\d{2}(?:\.\d)?)\s*(?:度(?!數)|°)", text)
    lo = 30 if strict else 10   # 長篇描述裡的「侍酒溫度 16-18度」不算
    if m and lo <= float(m.group(1)) <= 75 and not re.search(r"精米|溫|角|熱|冰", text[max(0, m.start() - 10):m.start()]):
        return float(m.group(1))
    if strict:
        return None
    # 寬鬆：任何 xx%，但排除折扣、精米步合等
    for m in re.finditer(r"(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*%", text):
        before = text[max(0, m.start() - 8):m.start()]
        after = text[m.end():m.end() + 6]
        if re.search(r"精米|步合|折|減|save|get|buy|up to", before, re.I) or re.search(r"off|折|回饋|現折", after, re.I):
            continue
        v = float(m.group(1))
        if 3 <= v <= 75:
            return v
    return None


NO_ABV = "no_abv"   # extra 標記：打開過商品頁，網站確實沒寫酒精濃度


def mark_abv_checked(p) -> None:
    """打開過商品頁後呼叫：沒有酒精濃度就標記（網頁上顯示「網站未標示」）。"""
    if p is None:
        return
    if p.abv:
        p.extra.pop(NO_ABV, None)
    else:
        p.extra[NO_ABV] = 1


def carry_abv(p, old: dict) -> None:
    """這次沒打開商品頁：沿用上次的酒精濃度或「網站未標示」標記。"""
    if not p.abv and old.get("abv"):
        p.abv = old["abv"]
    if not p.abv and (old.get("extra") or {}).get(NO_ABV):
        p.extra[NO_ABV] = 1


def clean(text: Optional[str]) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def abs_url(base: str, u: Optional[str]) -> Optional[str]:
    if not u:
        return None
    u = u.strip()
    if u.startswith("//"):
        return "https:" + u
    if u.startswith("http"):
        return u
    from urllib.parse import urljoin
    return urljoin(base, u)


def split_prices(prices: list[float]) -> tuple[Optional[float], Optional[float]]:
    """一張商品卡上找到多個價格時：最高當訂價，最低當促銷價。"""
    ps = sorted({p for p in prices if p and p > 0})
    if not ps:
        return None, None
    if len(ps) == 1:
        return ps[0], None
    return ps[-1], ps[0]


# ---------- 給「每天輪流抓一部分」的網站用 ----------

import json as _json
import os as _os

_DATA = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "docs", "data")


def previous_products(site: str) -> list[dict]:
    """上一次存檔中這個網站的商品（輪流抓的網站，沒輪到的商品沿用舊資料）。"""
    try:
        with open(_os.path.join(_DATA, "products.json"), encoding="utf-8") as f:
            return [p for p in _json.load(f) if p.get("site") == site]
    except Exception:  # noqa: BLE001
        return []


def load_state(site: str) -> dict:
    try:
        with open(_os.path.join(_DATA, f"state_{site}.json"), encoding="utf-8") as f:
            return _json.load(f)
    except Exception:  # noqa: BLE001
        return {}


def save_state(site: str, state: dict) -> None:
    _os.makedirs(_DATA, exist_ok=True)
    with open(_os.path.join(_DATA, f"state_{site}.json"), "w", encoding="utf-8", newline="\n") as f:
        _json.dump(state, f, ensure_ascii=False, separators=(",", ":"))


def sample(site: str, url: str, text: str) -> None:
    """留幾頁原始文字到 debug_samples.json，方便之後調整解析規則。"""
    try:
        from .browser import SAMPLES
        b = SAMPLES.setdefault(site, [])
        if len(b) < 3:
            b.append({"url": url, "text": text[:2500]})
    except Exception:  # noqa: BLE001
        pass
