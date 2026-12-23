"""網站清單。新增網站：在 sites/ 下加一個檔案（要有 SITE 和 crawl()），再加進 SITES。"""
from . import s609, changi, hkairport, ninecity, my9, icheers, chateaux, wine0222

# 代號: (模組, 顯示名稱, 首頁, 幣別, 說明)
SITES = {
    "609":    (s609,      "酒條通 609",       "https://www.609.com.tw/",              "TWD", "瀏覽器抓分類頁"),
    "changi": (changi,    "iShopChangi",      "https://www.ishopchangi.com/",         "SGD", "瀏覽器抓分類頁，按 LOAD MORE"),
    "hk":     (hkairport, "DUTY ZERO 香港",   "https://www.dutyzero.com.hk/",         "HKD", "瀏覽器抓分類頁（香港機場免稅店網店）"),
    "9city":  (ninecity,  "洋酒城 9city",     "https://www.9city.com.tw/",            "TWD", "在自己電腦執行（網站擋 GitHub）"),
    "my9":    (my9,       "買酒網 MY9",       "https://www.my9.com.tw/",              "TWD", "Shopify JSON"),
    "icheers":  (icheers,  "iCheers 愛酒窩(葡萄酒)",  "https://www.icheers.tw/",              "TWD", "在自己電腦執行（網站擋 GitHub）；只抓指定品牌的葡萄酒（Penfolds、Beringer、香檳王、酩悅、凱歌等 11 個）；酒莊頁＋商品頁"),
    "chateaux": (chateaux, "夏朵 Chateaux",   "https://www.chateaux.com.tw/",         "TWD", "列表頁全部更新（價格、庫存）＋商品頁每天輪流 2000 個"),
    "wine0222": (wine0222, "宸瀧",            "https://www.wine0222.com/",            "TWD", "品牌頁＋商品頁（價格僅供參考）"),
}

# 這些網站會擋 GitHub 的主機，只在自己電腦上跑（run_windows.bat）；
# GitHub 每日排程會跳過它們，保留上次在自己電腦抓到的資料。
LOCAL_ONLY = {"9city", "icheers"}
# 在自己電腦跑 run_windows.bat 時預設會跑的網站（GitHub 被擋的話也能在這裡補）
LOCAL_DEFAULT = {"9city", "icheers"}
