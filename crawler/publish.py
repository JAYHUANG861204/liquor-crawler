"""把這次爬到的資料安全地上傳到 GitHub（自己電腦和 GitHub 排程共用）。

不會跟另一邊同時上傳的資料衝突：
1. 從 sites.json 找出「這次成功跑完」的網站（last_success 等於這次的時間）
2. 把這些網站的資料先存在記憶體
3. 拿 GitHub 上最新版當底，只把這些網站的資料換進去，其他網站保持最新版的內容
4. 存檔、commit、push；如果 push 前 GitHub 又更新了，重做 3～4（最多 3 次）

用法：python -m crawler.publish "commit 訊息"
"""
from __future__ import annotations

import json
from collections import Counter
import os
import subprocess
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_FILES = ["docs/data", "docs/products.xlsx"]


def _identity() -> list[str]:
    """還沒設定 git 名字 / email 時用預設值，避免 commit 失敗。"""
    def has(key):
        r = subprocess.run(["git", "config", key], cwd=ROOT, capture_output=True, text=True)
        return r.returncode == 0 and r.stdout.strip()
    extra = []
    if not has("user.name"):
        extra += ["-c", "user.name=liquor-crawler-local"]
    if not has("user.email"):
        extra += ["-c", "user.email=liquor-crawler-local@users.noreply.github.com"]
    return extra


def git(*args, check=True, quiet=False) -> int:
    if not quiet:
        print("> git", " ".join(args), flush=True)
    r = subprocess.run(["git", *_identity(), *args], cwd=ROOT,
                       stdout=subprocess.DEVNULL if quiet else None, stderr=subprocess.DEVNULL if quiet else None)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 失敗")
    return r.returncode


def wait_unlocked(path: str, timeout_s: int = 180) -> None:
    """Windows 上檔案被 Excel 打開時無法更新：提醒使用者關掉，等它釋放。"""
    full = os.path.join(ROOT, path)
    end, warned = time.time() + timeout_s, False
    while os.path.exists(full) and time.time() < end:
        try:
            os.rename(full, full)        # 被其他程式開著時，Windows 會拒絕
            return
        except OSError:
            if not warned:
                print(f"  ！{path} 正在被其他程式使用（通常是 Excel 開著），請先關閉它，程式會自動繼續…", flush=True)
                warned = True
            time.sleep(3)


def clear_stale_lock(max_age_s: int = 600) -> None:
    """git 上次被中斷（關視窗、關機）會留下 index.lock，之後每次上傳都失敗。放超過 10 分鐘就刪掉。"""
    p = os.path.join(ROOT, ".git", "index.lock")
    try:
        if time.time() - os.path.getmtime(p) > max_age_s:
            os.remove(p)
            print("  清掉上次中斷留下的 git 鎖定檔", flush=True)
    except OSError:
        pass


def recover() -> None:
    """上次如果中途失敗（同步到一半），先清乾淨。只動資料檔，不動程式和 .venv。"""
    clear_stale_lock()
    git("rebase", "--abort", check=False, quiet=True)
    git("merge", "--abort", check=False, quiet=True)
    git("checkout", "--", *DATA_FILES, check=False, quiet=True)


def sync_latest() -> None:
    """程式和資料都換成 GitHub 最新版（.venv、紀錄檔等本機檔案不受影響）。"""
    clear_stale_lock()
    wait_unlocked("docs/products.xlsx")
    git("fetch", "origin", "main")
    git("reset", "--hard", "origin/main")


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default


def ran_sites() -> tuple[list[str], list[dict], dict]:
    """這次成功跑完的網站，以及它們的資料和狀態。"""
    from . import run
    st = _load(run.SITES_JSON, {"sites": []})
    now = st.get("updated")
    ran = [x["id"] for x in st.get("sites", []) if x.get("status") == "ok" and x.get("last_success") == now]
    products = [p for p in _load(run.PRODUCTS_JSON, []) if p["site"] in ran]
    # 狀態：這次有嘗試跑的網站都更新（失敗的也要讓網頁顯示「抓取失敗」）
    status = {x["id"]: x for x in st.get("sites", []) if x.get("last_run") == now or x["id"] in ran}
    return ran, products, status


def merge_and_save(ran: list[str], mine_products: list[dict], mine_status: dict, excel_images: bool = True) -> None:
    """以 GitHub 最新版為底，把這次跑的網站換進去。"""
    from . import run, excel
    from .clean import clean_all
    from .sites import SITES
    latest = _load(run.PRODUCTS_JSON, [])
    # iCheers 只留葡萄酒：還沒更新程式的電腦若又上傳了烈酒、清酒，這裡也會拿掉
    from .sites.icheers import wine_only
    latest = wine_only(latest)
    # 只清理這次自己跑的網站；其他網站沿用 GitHub 上的（可能是較新版程式清理過的，舊版電腦不要去改動它）
    mine_products, _ = clean_all(mine_products)
    st = _load(run.SITES_JSON, {"sites": []})
    # 這次筆數比 GitHub 上少一半以上（被擋、網站暫時異常、舊版程式）：先保留 GitHub 上的資料，不要蓋掉
    ran = list(ran)
    old_cnt = Counter(p["site"] for p in latest)
    new_cnt = Counter(p["site"] for p in mine_products)
    for sid in list(ran):
        if old_cnt[sid] >= 50 and new_cnt[sid] < old_cnt[sid] * 0.5:
            print(f"{sid} 這次只抓到 {new_cnt[sid]} 筆（網頁上現有 {old_cnt[sid]} 筆），少太多，先保留網頁上的資料", flush=True)
            ran.remove(sid)
            mine_products = [p for p in mine_products if p["site"] != sid]
            msg = f"這次只抓到 {new_cnt[sid]} 筆（原本 {old_cnt[sid]} 筆），已保留原本資料"
            if sid in mine_status:
                mine_status[sid] = dict(mine_status[sid], status="error", message=msg)
                old = next((x for x in st.get("sites", []) if x.get("id") == sid), {})
                if old.get("last_success"):
                    mine_status[sid]["last_success"] = old["last_success"]
    merged = [p for p in latest if p["site"] not in ran] + mine_products
    by_id = {x["id"]: x for x in st.get("sites", []) if x.get("name")}
    by_id.update(mine_status)
    # 網站清單：這版程式認得的 + GitHub 上已有的（較新版程式加的網站不要被舊電腦刪掉）
    site_ids = list(SITES) + [sid for sid in by_id if sid not in SITES]
    order = {sid: i for i, sid in enumerate(site_ids)}
    merged.sort(key=lambda p: order.get(p["site"], 99))
    counts = {}
    for p in merged:
        counts[p["site"]] = counts.get(p["site"], 0) + 1
    def entry(sid):
        e = dict(by_id.get(sid, {"id": sid}))
        if sid in SITES:   # 名稱、網址等以程式裡的為準
            _, name, home, currency, how = SITES[sid]
            e.update(name=name, home=home, currency=currency, how=how)
        return dict(e, count=counts.get(sid, 0))
    st["sites"] = [entry(sid) for sid in site_ids]
    st["updated"] = datetime.now(run.TW).isoformat(timespec="seconds")
    os.makedirs(run.DATA_DIR, exist_ok=True)
    with open(run.PRODUCTS_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(merged, f, ensure_ascii=False, indent=0)
    with open(run.SITES_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    print("  更新 Excel（含縮圖，需要一點時間）…", flush=True)
    try:
        excel.write(merged, {k: v[1] for k, v in SITES.items()}, run.XLSX, images=excel_images)
    except Exception as e:  # noqa: BLE001
        print("  ！Excel 縮圖失敗，改成不含縮圖：", e)
        excel.write(merged, {k: v[1] for k, v in SITES.items()}, run.XLSX, images=False)


def state_files(ran: list[str]) -> dict[str, bytes]:
    """輪流抓的網站（例如 iCheers）有進度檔，上傳時要一起帶上。"""
    out = {}
    for rel in ["docs/data/debug_samples.json"] + [f"docs/data/state_{sid}.json" for sid in ran]:
        p = os.path.join(ROOT, rel)
        if os.path.exists(p):
            with open(p, "rb") as f:
                out[rel] = f.read()
    return out


def publish(message: str, extra_files: dict[str, bytes] | None = None) -> bool:
    """上傳這次跑完的網站資料。成功回傳 True。extra_files：要一起放回去的檔案（例如 run.log）。"""
    ran, mine_products, mine_status = ran_sites()
    extra_files = {**(extra_files or {}), **state_files(ran)}
    if not mine_status:
        print("  這次沒有執行任何網站，不上傳。")
        return False
    if not ran:
        print("  這次沒有網站成功抓到新資料，只更新各網站的狀態。")
    for attempt in range(1, 4):
        try:
            sync_latest()
            merge_and_save(ran, mine_products, mine_status)
            for rel, data in (extra_files or {}).items():
                with open(os.path.join(ROOT, rel), "wb") as f:
                    f.write(data)
            git("add", *DATA_FILES)
            if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT).returncode == 0:
                print("  資料沒有變動，不用上傳")
                return True
            git("commit", "-q", "-m", f"{message}（{', '.join(ran) or '只更新狀態'}）")
            git("push", "origin", "HEAD:main")
            print(f"  上傳完成：{', '.join(ran) or '狀態'}", flush=True)
            return bool(ran)
        except RuntimeError as e:
            print(f"  ！第 {attempt} 次上傳失敗：{e}", flush=True)
            time.sleep(5 * attempt)
    return False


if __name__ == "__main__":
    msg = sys.argv[1] if len(sys.argv) > 1 else f"更新商品資料 {datetime.now():%Y-%m-%d %H:%M}"
    log = {}
    p = os.path.join(ROOT, "crawl-output.log")
    if os.path.exists(p):
        with open(p, "rb") as f:
            log["docs/data/run.log"] = b"".join(f.readlines()[-400:])
    raise SystemExit(0 if publish(msg, log) else 1)
