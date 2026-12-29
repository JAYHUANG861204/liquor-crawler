"""品牌名稱統一成英文。

網站上的品牌寫法很亂（中文、中英混寫、全大寫），這裡統一轉成英文，
讓網頁上的「品牌」下拉選單可以跨網站比價。
找不到對照時保留原文；新的對照直接加進 ZH_EN 就好。
"""
from __future__ import annotations

import re

# 中文品牌 → 英文品牌（長的寫前面，比對時會先比長的）
ZH_EN = {
    "約翰走路": "Johnnie Walker", "起瓦士": "Chivas Regal", "皇家禮炮": "Royal Salute",
    "麥卡倫": "The Macallan", "格蘭利威": "The Glenlivet", "格蘭菲迪": "Glenfiddich",
    "百富": "The Balvenie", "格蘭傑": "Glenmorangie", "格蘭多納": "Glendronach",
    "波摩": "Bowmore", "拉弗格": "Laphroaig", "樂加維林": "Lagavulin", "雅柏": "Ardbeg",
    "大摩": "The Dalmore", "蘇格登": "Singleton", "泰斯卡": "Talisker", "布萊迪": "Bruichladdich", "布赫拉迪": "Bruichladdich", "皇家礼炮": "Royal Salute",
    "格蘭冠": "Glen Grant", "坎貝爾": "Campbeltown", "亞伯樂": "Aberlour", "慕赫": "Mortlach",
    "布坎南": "Buchanan's", "百齡罈": "Ballantine's", "三隻猴子": "Monkey Shoulder",
    "噶瑪蘭": "Kavalan", "金車": "Kavalan", "響": "Hibiki", "山崎": "Yamazaki", "白州": "Hakushu",
    "余市": "Nikka", "宮城峽": "Nikka", "一甲": "Nikka", "竹鶴": "Nikka", "明石": "Akashi",
    "三得利": "Suntory",
    "傑克丹尼": "Jack Daniel's", "野火雞": "Wild Turkey", "美格": "Maker's Mark",
    "金賓": "Jim Beam", "尊美醇": "Jameson", "亡命之兔": "Dead Rabbit",
    "軒尼詩": "Hennessy", "馬爹利": "Martell", "人頭馬": "Rémy Martin", "拿破崙": "Courvoisier",
    "柑曼怡": "Grand Marnier", "君度": "Cointreau", "百利": "Baileys", "班尼迪克丁": "Benedictine",
    "坦奎利": "Tanqueray", "高登琴酒": "Gordon's", "高登 琴酒": "Gordon's", "高登倫敦": "Gordon's", "亨利爵士": "Hendrick's", "孟買藍鑽": "Bombay Sapphire",
    "灰雁": "Grey Goose", "絕對": "Absolut", "皇冠": "Smirnoff", "思美洛": "Smirnoff",
    "北海巨妖": "Kraken", "摩根船長": "Captain Morgan", "百加得": "Bacardi",
    "唐胡立歐": "Don Julio", "豪帥": "Jose Cuervo", "克斯阿蘇爾": "Clase Azul",
    "酩悅": "Moët & Chandon", "凱歌": "Veuve Clicquot", "唐培里儂": "Dom Pérignon",
    "路易侯德爾": "Louis Roederer", "寶林傑": "Bollinger", "泰廷爵": "Taittinger",
    "奔富": "Penfolds", "開木斯": "Caymus", "康士嘉": "Kongsgaard", "樂華": "Domaine Lafage",
    "野格": "Jägermeister", "絕對伏特加": "Absolut",
    "茅台": "Kweichow Moutai", "五糧液": "Wuliangye", "金門高粱": "Kinmen Kaoliang",
    "獺祭": "Dassai", "玉乃光": "Tamanohikari", "梅乃宿": "Umenoyado", "白鶴": "Hakutsuru",
    "鳳凰美田": "Hououbiden", "十四代": "Juyondai", "黑馬": "Kuroma",
    # 蘇格蘭威士忌酒廠 / 裝瓶商
    "布納哈本": "Bunnahabhain", "高原騎士": "Highland Park", "格蘭路思": "The Glenrothes", "吉拉": "Jura",
    "古董玩家": "Antiquary", "道格拉斯蘭恩": "Douglas Laing", "鄧肯泰勒": "Duncan Taylor", "格蘭艾樂奇": "GlenAllachie",
    "托本莫瑞": "Tobermory", "百齡譚": "Ballantine's", "拉佛格": "Laphroaig", "拉加維林": "Lagavulin",
    "羅夢德湖": "Loch Lomond", "塔木嶺": "Tamnavulin", "汀士頓": "Deanston", "坦度": "Tamdhu", "格蘭哥尼": "Glengoyne",
    "歐肯特軒": "Auchentoshan", "艾德多爾": "Edradour", "艾柏迪": "Aberfeldy", "克里尼利基": "Clynelish",
    "卡爾里拉": "Caol Ila", "帝王": "Dewar's", "失憶酒廠": "The Lost Distillery", "卡杜": "Cardhu",
    "格蘭帝": "Glen Scotia", "斯卡帕": "Scapa", "艾倫": "Arran", "齊侯門": "Kilchoman", "威海指南針": "Compass Box",
    "托明多": "Tomintoul", "卡梅倫橋": "Cameron Brig", "布萊德諾赫": "Bladnoch", "格蘭卡登": "Glencadam",
    "起瓦士": "Chivas Regal", "慕赫": "Mortlach", "阿貝": "Ardbeg", "格蘭花格": "Glenfarclas", "班瑞克": "BenRiach",
    "富特尼": "Old Pulteney", "達爾維尼": "Dalwhinnie", "歐本": "Oban", "龍摩恩": "Longmorn", "芬拉根": "Finlaggan",
    "波特阿希卡": "Port Askaig", "巴布萊爾": "Balblair", "格蘭陀崙特": "Glentauchers", "安努克": "anCnoc",
    "阿德莫爾": "Ardmore", "格蘭昆奇": "Glenkinchie", "皇家柏克萊": "Royal Brackla", "皇家藍勳": "Royal Lochnagar",
    "朗格羅": "Longrow", "仕高利達": "Scottish Leader", "老伯": "Old Parr", "格蘭莫雷": "Glen Moray",
    "格蘭多納": "Glendronach", "汀斯頓": "Deanston", "大摩": "The Dalmore", "雅柏": "Ardbeg",
    # 愛爾蘭 / 美國 / 加拿大 / 其他
    "布米爾": "Bushmills", "知更鳥": "Redbreast", "斯萊恩": "Slane", "都柏林自由": "Dublin Liberties",
    "吹哨者": "The Whistler", "肯塔基貓頭鷹": "Kentucky Owl", "布雷特": "Bulleit", "沃福": "Woodford Reserve",
    "四朵玫瑰": "Four Roses", "坦伯頓": "Templeton", "喬治迪凱爾": "George Dickel", "貝悅": "Basil Hayden",
    "伊凡威廉": "Evan Williams", "賽澤瑞克": "Sazerac", "水牛城": "Buffalo Trace", "西格拉姆": "Seagram's",
    "加拿大皇冠": "Crown Royal", "黑美人": "Black Velvet", "雅沐特": "Amrut", "保羅約翰": "Paul John",
    "麥格瑞": "Mackmyra", "史蘭利": "Slyrs", "星向": "Starward", "南投酒廠": "Nantou",
    # 日本
    "秩父": "Chichibu", "遊佐": "Yuza", "厚岸": "Akkeshi", "嘉之助": "Kanosuke", "富士山麓": "Kirin",
    "麒麟": "Kirin", "松井": "Matsui", "倉吉": "Kurayoshi", "長濱": "Nagahama", "戶河內": "Togouchi",
    "信州": "Mars", "津貫": "Mars", "駒之岳": "Mars", "櫻尾": "Sakurao", "輕井澤": "Karuizawa",
    # 其他烈酒 / 香檳 / 葡萄酒
    "巴黎之花": "Perrier-Jouët", "黑桃A": "Armand de Brignac", "庫克": "Krug", "雲霧之灣": "Cloudy Bay",
    "孟買藍寶石": "Bombay Sapphire", "猴子47": "Monkey 47", "水井坊": "Shui Jing Fang", "洋河": "Yang He",
    "塔牌": "Tapai", "馬爹利": "Martell",
    # 日本梅酒 / 果實酒
    "國盛": "Kunizakari", "蝶矢": "Choya", "中野BC": "Nakano BC", "道斯": "Dow's", "歌雅": "Gaja", "大七": "Daishichi", "梅乃宿": "Umenoyado",
}
_ZH_SORTED = sorted(ZH_EN, key=len, reverse=True)

# 英文寫法統一（全大寫、縮寫等）
EN_FIX = {
    "JOHNNIE WALKER": "Johnnie Walker", "MACALLAN": "The Macallan", "GLENLIVET": "The Glenlivet",
    "BALVENIE": "The Balvenie", "NIKKA": "Nikka", "SUNTORY": "Suntory",
}


# 由兩個字以上組成的英文品牌（從品名猜品牌時用）
EN_MULTI = [
    "Johnnie Walker", "Royal Salute", "Chivas Regal", "Monkey Shoulder", "Jack Daniel's", "Wild Turkey",
    "Four Roses", "Maker's Mark", "Jim Beam", "Grey Goose", "Captain Morgan", "Dead Rabbit", "Glen Grant",
    "Glen Moray", "Glen Scotia", "Old Pulteney", "Highland Park", "Louis Roederer", "Veuve Clicquot",
    "Dom Perignon", "Moët & Chandon", "Perrier Jouet", "Don Julio", "Clase Azul", "Five Farms", "Grand Marnier",
    "Bombay Sapphire", "Mount Gay", "Rémy Martin", "Remy Martin", "Cloudy Bay", "Black Velvet", "Crown Royal",
    "Buffalo Trace", "Woodford Reserve", "Compass Box", "Douglas Laing", "Duncan Taylor", "Loch Lomond",
    "Port Askaig", "Paul John", "Kentucky Owl", "Old Parr", "Scottish Leader", "Gut Hermannsberg",
    "Pierre Antonin", "Alex Gambal", "Domaine Lafage", "Louis Morette", "Oak Farm", "Kweichow Moutai",
    "Armand de Brignac", "Monkey 47", "Dead Rabbit", "The Whistler", "Evan Williams", "Basil Hayden",
]
_EN_MULTI_L = sorted(EN_MULTI, key=len, reverse=True)
CJK = re.compile(r"[\u3400-\u9fff]")
UNITS = re.compile(r"^(ml|cl|l|abv|vol|yo|years?|x)$", re.I)
# 英文描述字，不能單獨當品牌（品名「極 CRAFT 琴酒」的 CRAFT 不是品牌）
GENERIC_EN = re.compile(r"^(vol|abv|alc|ml|craft|gin|whisky|whiskey|vodka|rum|single|malt|reserve|select|selection|limited|edition|"
                        r"special|original|classic|premium|blend|blended|cask|sherry|port|gift|box|set|new|old|"
                        r"red|white|rose|rosé|brut|dry|extra|grand|cru|vintage|xo|vsop|vs|no|batch|small|years?|old|aged|"
                        r"gran|reserva|riserva|tawny|ruby|late|harvest|blanc|noir|rouge|cabernet|sauvignon|merlot|chardonnay|pinot|"
                        r"syrah|shiraz|grenache|riesling|malbec|zinfandel|tempranillo|sangiovese|nebbiolo|franc|"
                        r"bordeaux|bourgogne|champagne|cuvee|cuvée|brut|blend)$", re.I)
_DESCRIPTOR = re.compile(r"極品|極上|特選|莊園|系列|限定|限量|珍藏|典藏|原酒|單桶|雙桶|酒莊|蒸餾所|酒廠|紅牌|白牌|黑牌|調和|單一|純麥|麥芽|年|週年|版")


def _english_brand(text: str) -> str:
    """從英文品名取品牌：先比對多字品牌，否則取第一個字（The 開頭取兩個字）。"""
    en = _english_part(text)
    if not en:
        return ""
    low = en.lower()
    for b in _EN_MULTI_L:
        if low.startswith(b.lower()):
            return b
    # 品名像「AS WE GET IT高地雪莉桶…」：英文片語後面直接接中文，整段（4 個字內、不含數字）就是品牌
    m = re.match(r"^([A-Za-zÀ-ÿ'’&.\- ]{2,40}?)\s*[\u3400-\u9fff]", text.strip())
    if m and not re.search(r"\d", m.group(1)) and 1 <= len(m.group(1).split()) <= 4 \
            and not GENERIC_EN.match(m.group(1).split()[0]):
        return m.group(1).strip()
    words = [w for w in re.sub(r"\d+$", "", en).split()]
    while words and (GENERIC_EN.match(words[0]) or re.fullmatch(r"\d+", words[0])):
        words = words[1:]           # 「10 Years Old Tawny Port」開頭的描述字不是品牌
    if not words:
        return ""
    if words[0].lower() == "the" and len(words) > 1:
        return " ".join(words[:2])
    return words[0]


_PLACES = ("南非|法國|西班牙|義大利|意大利|智利|澳洲|澳大利亞|美國|紐西蘭|德國|日本|蘇格蘭|愛爾蘭|阿根廷|葡萄牙|台灣|"
           "英國|泰國|中國|韓國|奧地利|匈牙利|加拿大|墨西哥|荷蘭|比利時|瑞典|芬蘭|波蘭|俄羅斯|以色列|印度|希臘|丹麥|捷克")


def _chinese_head(name: str) -> str:
    """全中文品名：取酒類名稱、數字、英文之前的那段，再去掉「系列、限定」這類描述字，最多 6 個字。"""
    # 品名開頭的國家／產區（「英國 愛丁堡 經典 琴酒」「南非 愛瑪樂」）不是品牌，先拿掉
    name = re.sub(r"^(?:%s)(?:高地|低地)?\s+" % _PLACES, "", (name or "").strip())
    name = re.sub(r"^\d{2}(?:\.\d)?\s*度\s*", "", name)     # 「53度酒仙」的度數不是品牌
    head = re.split(r"[A-Za-z\d\s（(／/\-]|琴酒|威士忌|白蘭地|干邑|葡萄酒|紅酒|白酒|粉紅酒|香檳|氣泡酒|清酒|伏特加|"
                    r"蘭姆酒|龍舌蘭|利口酒|啤酒|梅酒|柚子酒|果實酒|水果酒|奶酒|高粱|甜酒|雪莉酒|波特酒|"
                    r"白稍南|白蘇維濃|長相思|夏多內|霞多麗|卡本內|梅洛|黑皮諾|希哈|麗絲玲|格那希|田帕尼優|山吉歐維榭|"
                    r"內比歐露|馬爾貝克|金粉黛|灰皮諾|副牌|正牌|阿蒙提雅多|菲諾|歐洛羅索|佩德羅|"
                    r"芒果|柑橘|紫蘇|紅茶|綠茶|玫瑰|茉莉花|柚子|檸檬|草莓|桃子|水蜜桃|蜂蜜|黑糖|抹茶|荔枝|青梅|白桃|蘋果|葡萄柚", name or "")[0]
    head = re.sub(r"^(?:%s)(?:高地|低地)?" % _PLACES, "", head)
    m = _DESCRIPTOR.search(head)
    if m and m.start() >= 2:
        head = head[:m.start()]
    return head if len(head) <= 8 else head[:8]


def _english_part(text: str) -> str:
    """取出中英混寫裡的英文部分，例如 'Kongsgaard 康士嘉酒莊' → 'Kongsgaard'。"""
    parts = re.findall(r"(?:\d+(?:st|nd|rd|th)\s|[A-Za-zÀ-ÖØ-öø-ÿ])[A-Za-zÀ-ÖØ-öø-ÿ0-9'’&.\- ]*[A-Za-zÀ-ÖØ-öø-ÿ0-9.'’]", text or "", re.I)
    unit = re.compile(r"^(\d+\s*)?(ml|cl|l|lt|ltr|abv|vol|yo|yrs?|years?|x)$", re.I)
    parts = [re.sub(r"^(ml|cl|ltr|lt|l)(?=\s|$)\s*", "", p.strip(), flags=re.I) for p in parts]
    parts = [p for p in parts if len(p) >= 2 and not unit.match(p)]
    return parts[0] if parts else ""


EXTRA_CANON = ["Louis XIII", "Dewar's", "Rémy Martin", "Moët & Chandon", "Perrier-Jouët", "Dom Pérignon",
               "Hennessy", "Martell", "Courvoisier", "Penfolds", "Kavalan", "Yamazaki", "Hibiki", "Hakushu"]


def _ckey(b: str) -> str:
    import unicodedata
    b = unicodedata.normalize("NFKD", b).encode("ascii", "ignore").decode()
    b = re.sub(r"^the\s+", "", b.strip(), flags=re.I)
    return re.sub(r"[^a-z0-9]", "", b.lower())


# 同一個品牌的不同寫法統一成一種（The Glen Grant / GLEN GRANT → Glen Grant；DEWARS → Dewar's）
CANON = {}
for _b in list(ZH_EN.values()) + EN_MULTI + EXTRA_CANON:
    CANON.setdefault(_ckey(_b), _b)


ALIAS = {"chateaucheval": "Château Cheval Blanc", "chateauleovillelas": "Château Léoville Las Cases", "chateaucos": "Château Cos d'Estournel", "ocho8": "Ocho", "moetetchandon": "Moët & Chandon", "veuveclicquotponsardin": "Veuve Clicquot"}


# 同一品牌的重音、連字號、大小寫寫法不同，統一成一種（下拉選單才不會出現兩個）
for _b in ["KAH", "Roku", "Yu", "DITA", "Dr. Loosen", "St-Rémy", "Patrón", "Château d'Esclans", "Grant's", "Teacher's", "Piper-Heidsieck",
           "Château Lafite Rothschild", "St. Germain", "Quinta do Noval", "Jacob's Creek", "Château Croizet-Bages", "Château de Camensac",
           "Graham's", "Terrazas de los Andes", "Château Phélan Ségur", "Coup de Foudre", "Espolòn", "Angel's Envy", "Roe & Co",
           "Flechas de los Andes", "Baker's", "Omar", "Wolfburn", "Luzhou Laojiao", "Château Lynch-Bages", "Château Cos d'Estournel",
           "Vieux Château Certan", "Castelgiocondo", "Château Ducru-Beaucaillou", "Château La Mission Haut-Brion", "Château d'Yquem",
           "Château Haut-Brion", "Seña", "Château Branaire-Ducru", "HdV"]:
    ALIAS.setdefault(_ckey(_b), _b)


def _canon(b: str) -> str:
    if not b:
        return b
    if _ckey(b) in ALIAS:
        return ALIAS[_ckey(b)]
    b = re.sub(r"^(Ch\.|Chateau|Château|CHATEAU|CHÂTEAU)\s+", "Château ", b)   # Ch. / Chateau → Château
    return CANON.get(_ckey(b), b)


def _fix_case(b: str) -> str:
    """全大寫的品牌改成首字大寫（WARWICK → Warwick），4 個字以內的縮寫保留（JD&S、CASS）。"""
    if b.isupper() and len(re.sub(r"[^A-Z]", "", b)) > 4:
        b = " ".join(w.capitalize() if w.isalpha() else w for w in b.split())
    return re.sub(r"\b(\d+)(ST|ND|RD|TH)\b", lambda m: m.group(1) + m.group(2).lower(), b)


def _normalize(brand: str | None, name: str = "") -> str:
    """回傳英文品牌。brand 是網站給的品牌欄位（可能沒有），name 是品名。

    順序：中文對照表 → 網站品牌欄位的英文 → 品名的英文（品名開頭是英文時）→ 品名開頭的中文。
    """
    for src in (brand or "", name or ""):
        for zh in _ZH_SORTED:
            if zh in src:
                return ZH_EN[zh]
    if brand:
        en = _english_part(brand)
        if en:
            return _fix_case(EN_FIX.get(en.upper(), en))
        return brand.strip()
    name = re.sub(r"^\d{2}(?:\.\d)?\s*度\s*", "", (name or "").strip())   # 「53度酒仙」的度數不是品牌
    if name and not CJK.match(name[0]):
        en = _english_brand(name)
        if en:
            return _fix_case(EN_FIX.get(en.upper(), en))
    # 「天文台 The Observatory 20年」：中文名後面接英文品牌時，取英文（4 個字內、遇到數字或中文就停）
    m = re.match(r"^[\u3400-\u9fff]+\s+((?:The\s+)?[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’&.\-]*(?:\s+[A-Za-zÀ-ÿ'’&.\-]+){0,3}?)(?=\s+\d|\s*[\u3400-\u9fff]|\s*$|\s+\d)", name)
    if m:
        seg = m.group(1).strip()
        low = seg.lower()
        for b in _EN_MULTI_L:
            if low.startswith(b.lower()):
                return b
        if not UNITS.match(seg) and not GENERIC_EN.match(seg.split()[0]):
            return _fix_case(seg)
    head = _chinese_head(name)
    if head:
        return head
    en = _english_brand(name)
    if en:
        return _fix_case(en)
    # 英文部分都是等級／品種（例如「Gran Reserva Cabernet Sauvignon 銀面具特選…」）：改用中文名稱
    cjk = re.search(r"[\u3400-\u9fff][\u3400-\u9fff\w]*", name)
    if cjk and not CJK.match(name[0]):
        h = _chinese_head(cjk.group(0))
        if h:
            return h
    # 品名開頭就是酒類名稱（例如「梅酒王720ml」）：去掉容量和數字後的整段
    return re.split(r"\d|\s|（|\(", name)[0][:8] or name[:8]


_ESTATE = re.compile(r"^(ch\.?|chateau|château|domaine|dom\.?|bodegas?|tenuta|castello|weingut|clos)$", re.I)


def _estate(name: str) -> str:
    """「Chateau Lanessan Chateau Lanessan 2003…」→「Château Lanessan」：酒莊字首後面的字，
    遇到年份、中文、等級字或開始重複（「d Issan Blason d Issan」）就停，最多 4 個字。"""
    words = (name or "").strip().split()
    if not words or not _ESTATE.match(words[0]):
        return ""
    out = []
    for w in words[1:]:
        if re.search(r"\d|[\u3400-\u9fff(（]", w) or _ESTATE.match(w) or re.match(
                r"^(Grand|Cru|Premier|1er|Blanc|Rouge|Brut|Reserve|Réserve|Vieilles|Cuvee|Cuvée|Second|Blason|Red|White|Wine|Rose|Rosé)$", w, re.I):
            break
        if out and w.lower() == out[0].lower():       # 名字開始重複
            break
        out.append(w)
        if sum(1 for x in out if not re.match(r"^(d'?|d’|de|du|des|la|le|les|di|del)$", x, re.I)) >= 2:
            break
    if not out or all(re.match(r"^(d'?|de|du|des|la|le|les)$", w, re.I) for w in out):
        return ""
    nxt = words[len(out) + 1] if len(words) > len(out) + 1 else ""
    if re.match(r"^(Haut|Saint|St\.?|Petit|Grand|Mont)$", out[-1], re.I) and re.match(r"^[A-ZÀ-Ý][\w'’\-]+$", nxt) \
            and not _ESTATE.match(nxt):
        out.append(nxt)          # 「Haut Brion」「Saint Pierre」是一個名字
    rest = " ".join(out).strip("'’ ")
    if sum(c.isupper() for c in rest) > sum(c.islower() for c in rest):   # CHATEAU NICOT → Château Nicot
        rest = " ".join(w.capitalize() if not re.match(r"^(D'|DE|DU|LA|LE|LES)$", w) else w.lower().replace("d'", "d'")
                        for w in rest.split())
    return words[0] + " " + rest


ZH_PRODUCER = re.compile(r"([\u3400-\u9fff·]{2,12}?(?:酒莊|酒堡|堡|酒廠|莊園|酒窖|香檳|商社|酒商))")


def wine_producer(name: str, current: str = "") -> str:
    """葡萄酒的酒莊：英文是「Château 瑪歌」這種完整酒莊名就用英文；
    否則（英文只抓到第一個字，例如 Maison、Peter、Vina）改用中文酒莊名「麥可爵士酒莊」。"""
    if current and _ESTATE.match(current.split()[0]) and len(current.split()) >= 2:
        return current
    first = (name or "").split()[0] if (name or "").split() else ""
    if current and len(current.split()) >= 1 and current.split()[0].lower() != first.lower():
        return current          # 「Champagne Bollinger …」→ Bollinger：英文品牌不是第一個字，表示已經挑過了
    m = ZH_PRODUCER.search(name or "")
    return m.group(1) if m else current


def normalize(brand: str | None, name: str = "") -> str:
    b = _normalize(brand, name)
    if b and _ESTATE.match(b.strip()):        # 只剩「Chateau」「Domaine」：補上酒莊名
        b = _estate(name) or b
    if b and re.fullmatch(r"(les|la|le|l'|el|il|the)", b.strip(), re.I):   # 只剩冠詞：取開頭幾個字（Les Remparts de Ferriere）
        ws = []
        for w in (name or "").split():
            if re.search(r"\d|[\u3400-\u9fff(（]", w) or len(ws) >= 4:
                break
            ws.append(w)
        if len(ws) >= 2:
            b = _fix_case(" ".join(ws))
    return _canon(b)
