"""事故地點的定位（片 2）與警政署紀錄的比對（片 3）：從新聞內文找路口或路段，對上警方的一件；分不開或推不出就不猜。
欄位與規則見 specs/021-accident-site-evidence/data-model.md；正式管線不 import 這個模組（FR-007）。"""
import csv
import io
import os
import re
import unicodedata
import zipfile
import zlib
from datetime import date, datetime, timedelta, timezone
from datetime import time as dt_time

_CJK = "\u4e00-\u9fff"
_NUM = "[0-9一二三四五六七八九十]"
_SUFFIX = "(?:大道|路|街)"
_TAIL = rf"(?:{_NUM}{{1,3}}段)?(?:{_NUM}{{1,4}}巷)?(?:{_NUM}{{1,4}}弄)?"
_CONNECTORS = "與和、/及"
# 連接詞之後到「口」之前的整段要是一條路：路名本體 2～4 字，不含連接詞、「路」「街」與介詞（「民生路的路口」不是一條路）
_B = re.compile(rf"((?:(?![與及、/岔叉路街的在於到])[{_CJK}]){{2,4}}?{_SUFFIX}{_TAIL})(交岔路口|交叉路口|交岔口|交叉口|路口|口)")
_ROAD_END = re.compile(rf"{_SUFFIX}{_TAIL}$")
_CHUNK_END = re.compile(rf"[{_CJK}0-9]*$")
_EDGE = re.compile(r"[0-9]+[日時分點許]*|[區鄉鎮縣]")
_CUT_WORDS = re.compile(r"昨天|今天|前天|當天|今日|昨日|今晚|昨晚|當晚|上午|下午|中午|晚間|凌晨|清晨|傍晚|深夜|"
                        r"晚上|早上|夜間|早晨|日前|"
                        r"經過|通過|路過|行經|途經|前往|行駛|駛入|進入|轉入|左轉|右轉|直行|指出|表示|說")
# 單字的介詞與動詞也可能是路名的第一個字（沿海路、經國路、行善路）：只當候選的切點，切出不只一個合格的路名就不定位
_CUT_CHARS = set("在於經沿往至到從由近向的時許分日指稱為是入轉行")
_NOT_IN_NAME = set("該此這那其個騎男女警名輛在於的")
# 不論左邊界是什麼，邊界到路尾之間要剛好是路名的形狀：兩個字，後面只能接方位與數字（民族一、中山北、文心南五）
_SHAPE = re.compile(rf"[{_CJK}]{{2}}[東西南北]?[一二三四五六七八九十]*")
_HOUSE_NUMBER = re.compile(r"[0-9]+(?:之[0-9]+)?號(?!誌)")
_MILEAGE = re.compile(r"(國道[0-9一二三四五六七八九十]+號|台[0-9]+[甲乙丙]?線|[縣鄉]道[0-9]+(?:之[0-9]+)?[線號]?)"
                      r"[^0-9，,。！？；;\n]{0,12}?[0-9]+(?:\.[0-9]+)?(?:公里|[kK])")
_SENTENCE = re.compile(r"[^。！？!?；;\n]+[。！？!?；;]?")
_CN = {c: i for i, c in enumerate("一二三四五六七八九", 1)}
_CITIES = ("台北市", "新北市", "桃園市", "台中市", "台南市", "高雄市", "基隆市", "新竹市", "嘉義市", "新竹縣", "苗栗縣",
           "彰化縣", "南投縣", "雲林縣", "嘉義縣", "屏東縣", "宜蘭縣", "花蓮縣", "台東縣", "澎湖縣", "金門縣", "連江縣")
_ADMIN = re.compile(rf"({'|'.join(_CITIES)})([{_CJK}]{{1,3}}[區鄉鎮]|(?<=縣)[{_CJK}]{{2}}市)?$")
_NOT_DISTRICTS = {"市區", "社區", "園區", "校區", "山區", "郊區", "轄區", "地區", "鬧區", "特區", "營區", "學區", "景區", "商區",
                  "災區"}


def _cn_number(s: str):
    if "十" not in s:
        return _CN[s] if len(s) == 1 else None
    tens, _, ones = s.partition("十")
    if len(tens) > 1 or len(ones) > 1:
        return None
    return (_CN[tens] if tens else 1) * 10 + (_CN[ones] if ones else 0)


def _section(m) -> str:
    n = _cn_number(m.group(1))
    return m.group(0) if n is None else f"{n}段"


def _normalise_text(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").replace("臺", "台")


def normalize_road(road: str) -> str:
    """臺→台、全形轉半形、段的中文數字轉阿拉伯；其餘照字面（不展開共用的字尾，已定 2026-12-05）。"""
    return re.sub(r"([一二三四五六七八九十]{1,3})段", _section, _normalise_text(road))


def unlocated(reason: str, source: str = "body") -> dict:
    return {"level": "none", "city": None, "district": None, "roads": [], "quote": None,
            "source": source, "reason": reason}


def _admin(prefix: str) -> tuple:
    """緊貼在路名前面的縣市（22 個之一）與區；區要緊接在縣市後面，縣轄市只接在縣後面，取不到就是 None，不猜（c88ee5a-5）。"""
    m = _ADMIN.search(prefix)
    if not m:
        return None, None
    return m.group(1), (None if m.group(2) in _NOT_DISTRICTS else m.group(2))


def _name(head: str, bare: bool):
    """head 是路名尾巴（路／街／大道）之前的字；回 (路名本體, 它前面的字) 或 None。"""
    start, admin = 0, False
    for m in _EDGE.finditer(head):
        start, admin = m.end(), m.group() in "區鄉鎮縣"
    for j in range(len(head) - 3, start + 1, -1):
        if head[j] == "市":
            start, admin = j + 1, True
            break
    words = [m.end() for m in _CUT_WORDS.finditer(head, start)]
    if words:
        start, admin = words[-1], False
    if bare and not admin:
        return None
    cuts = [start] if admin else [start] + [start + k + 1 for k, c in enumerate(head[start:]) if c in _CUT_CHARS]
    # 緊接標點、前面沒有任何邊界時，四個字多半是動詞加路名（「指九如二路」），只信三個字以內
    valid = [c for c in cuts if 2 <= len(head) - c <= (4 if c > 0 else 3) and not _NOT_IN_NAME & set(head[c:])]
    # 多出形狀以外的字＝規則不認得的左邊文字（「晚上」「指出」的「出」），定位不到，不把它吃進路名
    if len(valid) != 1 or not _SHAPE.fullmatch(head[valid[0]:]):
        return None
    return head[valid[0]:], head[:valid[0]]


def _road_before(text: str, bare_ok: bool = False):
    """緊貼在 text 結尾的路名；回 (路名, 縣市, 區) 或 None。"""
    chunk = _CHUNK_END.search(text).group()
    m = _ROAD_END.search(chunk)
    if m:
        found = _name(chunk[:m.start()], bare=False)
        tail = chunk[m.start():]
    elif bare_ok:
        found, tail = _name(chunk, bare=True), ""
    else:
        return None
    if found is None:
        return None
    name, prefix = found
    return (name + tail, *_admin(prefix))


def _intersections(norm: str):
    for k, c in enumerate(norm):
        if c not in _CONNECTORS:
            continue
        m = _B.match(norm, k + 1)
        if m and _NOT_IN_NAME & set(m.group(1)):
            continue
        # B 也要剛好是路名的形狀，多出的字（「附近民生路」的「附近」）不吃進路名，定位不到（已定 2026-12-05）
        if m and not _SHAPE.fullmatch(_ROAD_END.sub("", m.group(1))):
            continue
        a = m and _road_before(norm[:k], bare_ok=c == "、")
        if a and a[0] != m.group(1):
            yield [a[0], m.group(1)], a[1], a[2]


def _segments(norm: str):
    for m in _HOUSE_NUMBER.finditer(norm):
        road = _road_before(norm[:m.start()])
        if road:
            yield [road[0]], road[1], road[2]
    for m in re.finditer("路段", norm):
        road = _road_before(norm[:m.start()])
        if road:
            yield [road[0]], road[1], road[2]
    for m in _MILEAGE.finditer(norm):
        yield [m.group(1)], None, None


def _pick(found: list, source: str):
    """found 是 [(roads, 縣市, 區, 原句)]；同一個地點（路名集合相同）只算一個，兩個以上就分不開。"""
    places = {}
    for roads, city, district, quote in found:
        places.setdefault(frozenset(roads), (roads, city, district, quote))
    if len(places) > 1:
        return unlocated("multiple_events", source)
    roads, city, district, quote = next(iter(places.values()))
    return {"level": None, "city": city, "district": district, "roads": roads, "quote": quote,
            "source": source, "reason": None}


def locate(text: str, source: str = "body") -> dict:
    """路口優先；沒有路口才看路段（一條路名加門牌、里程或「路段」）。兩個以上不同的地點是 multiple_events。"""
    ints, segs = [], []
    for s in _SENTENCE.finditer(text or ""):
        quote = s.group().strip()
        norm = _normalise_text(s.group())
        ints += [([normalize_road(r) for r in roads], city, district, quote) for roads, city, district in _intersections(norm)]
        segs += [([normalize_road(r) for r in roads], city, district, quote) for roads, city, district in _segments(norm)]
    for level, found in (("intersection", ints), ("segment", segs)):
        if found:
            loc = _pick(found, source)
            if loc["level"] is None:
                loc["level"] = level
            return loc
    return unlocated("no_location_in_text", source)


# ── 警政署逐案資料（片 3，data-model.md「警方紀錄」） ────────────────────────

POLICE_DATASETS = ("a1_realtime", "a2_monthly", "yearly")
_KEY = ("發生日期", "發生時間", "發生地點")
_KIND = ("當事者區分-類別-大類別名稱-車種", "當事者區分-類別-子類別名稱-車種")
_PARTY = (*_KIND, "當事者行動狀態子類別名稱", "肇因研判子類別名稱-個別")
_FIELDS = ("道路型態大類別名稱", "道路型態子類別名稱", "事故位置大類別名稱", "事故位置子類別名稱", "號誌-號誌種類名稱",
           "號誌-號誌動作名稱", "速限-第1當事者", "車道劃分設施-分向設施大類別名稱", "車道劃分設施-分向設施子類別名稱",
           "車道劃分設施-分道設施-快車道或一般車道間名稱", "車道劃分設施-分道設施-快慢車道間名稱",
           "車道劃分設施-分道設施-路面邊線名稱", "路面狀況-路面鋪裝名稱", "路面狀況-路面狀態名稱", "路面狀況-路面缺陷名稱",
           "道路障礙-視距品質名稱", "道路障礙-視距名稱", "光線名稱")
POLICE_COLUMNS = (*_KEY, "經度", "緯度", "死亡受傷人數", "肇因研判子類別名稱-主要", *_PARTY, *_FIELDS)
_PACKAGING = {"file.csv", "manifest.csv", "schema-file.csv"}  # data.gov.tw 打包附的說明檔，不是資料
_FORMATS = {"發生日期": re.compile(r"[0-9]{8}"), "發生時間": re.compile(r"[0-9]{6}"),
            "死亡受傷人數": re.compile(r"死亡([0-9]+);受傷([0-9]+)")}


class PoliceRefused(Exception):
    """這一份資料不接（FR-012）；訊息就是印出來的原因。"""


def _police_files(path: str) -> list:
    """[(檔名, 開檔函式)]：目錄往下找 .csv 與 .zip，ZIP 讀裡面的 .csv；說明檔略過，同名的資料檔出現兩次就拒讀。"""
    paths = sorted(os.path.join(d, f) for d, _, fs in os.walk(path) for f in fs) if os.path.isdir(path) else [path]
    found = []
    for p in paths:
        if p.lower().endswith(".zip"):
            z = zipfile.ZipFile(p)
            found += [(n, lambda z=z, n=n: io.TextIOWrapper(z.open(n), encoding="utf-8-sig", newline=""))
                      for n in z.namelist() if n.lower().endswith(".csv")]
        elif p.lower().endswith(".csv"):
            found.append((p, lambda p=p: open(p, encoding="utf-8-sig", newline="")))
    files, seen = [], set()
    for name, opener in found:
        name = os.path.basename(name)
        if name in _PACKAGING:
            continue
        if name in seen:
            raise PoliceRefused(f"同一個檔讀到兩次：{name}")
        seen.add(name)
        files.append((name, opener))
    if not files:
        raise PoliceRefused(f"沒有資料檔（.csv 或 .zip）：{path}")
    return files


def _float(s: str):
    try:
        return float(s)
    except ValueError:
        return None


def _event(dataset: str, row: dict) -> dict:
    d, t = row["發生日期"], row["發生時間"]
    deaths, injuries = _FORMATS["死亡受傷人數"].fullmatch(row["死亡受傷人數"]).groups()
    return {"dataset": dataset, "period": None, "date": f"{d[:4]}-{d[4:6]}-{d[6:]}", "time": f"{t[:2]}:{t[2:4]}:{t[4:]}",
            "place": row["發生地點"], "lat": _float(row["緯度"]), "lon": _float(row["經度"]),
            "fields": {k: row[k] for k in _FIELDS}, "parties": [], "main_cause": row["肇因研判子類別名稱-主要"],
            "deaths": int(deaths), "injuries": int(injuries)}


def _party(row: dict) -> dict:
    return {"kind": "/".join(row[k] for k in _KIND if row[k]), "action": row["當事者行動狀態子類別名稱"],
            "cause": row["肇因研判子類別名稱-個別"]}


def _rows(name: str, f):
    reader = csv.DictReader(f)
    missing = [c for c in POLICE_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise PoliceRefused(f"缺欄位 {'、'.join(missing)}")
    for n, row in enumerate(reader, 2):
        rest = [row[k] for k in reader.fieldnames[1:]] + row.get(None, [])
        if not any(rest):
            continue  # 頁尾（資料提供日期、事故類別）只有第一欄有值；年度檔的頁尾比表頭少一欄
        if None in rest or None in row:
            width = len(reader.fieldnames) + len(row.get(None, [])) - rest.count(None)
            raise PoliceRefused(f"{name} 第 {n} 列有 {width} 欄，表頭有 {len(reader.fieldnames)} 欄")
        for col, pattern in _FORMATS.items():
            if not pattern.fullmatch(row[col]):
                raise PoliceRefused(f"{name} 第 {n} 列的 {col} 不是預期的格式：{row[col]}")
        yield row


def read_police(dataset: str, path: str, keep=None) -> dict:
    """每個當事者一列，用發生日期＋發生時間＋發生地點併成一件；keep(發生地點) 為假的件只計數、不留。
    最新一期是資料裡最晚的發生日期（11-08 下載的 A2 10 月檔只到 10-18，期別看不出來）。"""
    try:
        files = _police_files(path)
    except (OSError, zipfile.BadZipFile) as e:
        raise PoliceRefused(f"讀不了 {path}：{e}") from e
    rows, dates, events = 0, set(), {}
    for name, opener in files:
        try:
            with opener() as f:
                for row in _rows(name, f):
                    rows += 1
                    dates.add(row["發生日期"])
                    key = tuple(row[k] for k in _KEY)
                    if key not in events:
                        events[key] = _event(dataset, row) if keep is None or keep(row["發生地點"]) else None
                    if events[key] is not None:
                        events[key]["parties"].append(_party(row))
        except (OSError, UnicodeDecodeError, csv.Error, zipfile.BadZipFile, zlib.error, EOFError) as e:
            raise PoliceRefused(f"讀不了 {name}：{e}") from e
    if not rows:
        raise PoliceRefused("沒有資料列")
    first, last = (f"{d[:4]}-{d[4:6]}-{d[6:]}" for d in (min(dates), max(dates)))
    records = [e for e in events.values() if e is not None]
    for e in records:
        e["period"] = f"{first}～{last}"
    return {"dataset": dataset, "period": f"{first}～{last}", "latest": last, "rows": rows, "events": len(events),
            "records": records}



# ── 新聞事故的日期、時段、車種、死傷（research R6） ───────────────────────────

_TAIPEI = timezone(timedelta(hours=8))  # articles.published 存 UTC；台灣沒有日光節約
_DAY_WORDS = {"今天": 0, "今日": 0, "今晚": 0, "今早": 0, "今晨": 0, "昨天": 1, "昨日": 1, "昨晚": 1, "昨夜": 1, "昨早": 1,
              "昨晨": 1, "前天": 2}
_DAY = re.compile(r"[今昨前]\(([0-9]{1,2})\)日|" + "|".join(_DAY_WORDS))
_PARTS = ("凌晨", "清晨", "早上", "上午", "中午", "下午", "傍晚", "晚上", "晚間", "深夜", "半夜", "夜間")
_PM = ("下午", "傍晚", "晚上", "晚間")
_CLOCK = re.compile(rf"({'|'.join(_PARTS)})?([0-9]{{1,2}})[時點](?:([0-9]{{1,2}})分|(半))?")
_PART = re.compile("|".join(_PARTS))
_CAR = "小客車(含客、貨兩用)"
_TRAILERS = ("曳引車", "半聯結車", "全聯結車")
_TRUCKS = ("小貨車", "大貨車", *_TRAILERS)
# 新聞的車種詞 → 警方當事者的車種：大類別，或「大類別/子類別」（行人在「人」底下，跟乘客分開）
VEHICLE_KINDS = {
    "機車": ("機車",), "摩托車": ("機車",), "重機": ("機車",), "汽車": (_CAR, *_TRUCKS, "大客車", "特種車"),
    "轎車": (_CAR,), "小客車": (_CAR,), "自小客": (_CAR,), "休旅車": (_CAR,), "計程車": (_CAR,), "小黃": (_CAR,),
    "貨車": _TRUCKS, "小貨車": ("小貨車",), "大貨車": ("大貨車",), "聯結車": _TRAILERS, "曳引車": ("曳引車",),
    "砂石車": ("大貨車", *_TRAILERS), "大客車": ("大客車",), "遊覽車": ("大客車",), "公車": ("大客車",), "客運": ("大客車",),
    "巴士": ("大客車",), "自行車": ("慢車",), "腳踏車": ("慢車",), "單車": ("慢車",), "電動自行車": ("慢車",),
    "微型電動二輪車": ("慢車",), "行人": ("人/行人",),
}
# 含車種字、但說的是設施或泛稱的詞：比對到就略過，不算車種
_NOT_VEHICLES = ("汽機車", "司機車", "機車道", "機車待轉區", "機車優先道", "公車站", "公車專用道", "客運站", "自行車道",
                 "腳踏車道", "行人穿越道")
_VEHICLE = re.compile("|".join(sorted((*VEHICLE_KINDS, *_NOT_VEHICLES), key=len, reverse=True)))
_N = "([0-9]+|[一二兩三四五六七八九十]{1,3})"
_DEATHS = re.compile(rf"{_N}死|{_N}人(?:死亡|身亡|喪命|罹難|不治)|死亡{_N}人")
_INJURIES = re.compile(rf"{_N}(?:人)?(?:輕重|輕|重|受)?傷(?!亡)|受傷{_N}人")
_DIED = re.compile("不治|身亡|喪命|罹難|死亡車禍|當場死亡|宣告死亡")


def _published_day(published):
    try:
        t = datetime.fromisoformat(str(published).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(_TAIPEI).date()


def _day_of_month(day: date, n: int):
    """day 當天或之前最近的 n 號；上個月沒有那一天就是 None。"""
    prev = day.replace(day=1) - timedelta(days=1)
    for y, m in ((day.year, day.month), (prev.year, prev.month)):
        try:
            d = date(y, m, n)
        except ValueError:
            continue
        if d <= day:
            return d
    return None


def accident_date(text: str, quote, published):
    """發布日（台北）加「今天」「昨（21）日」；先看依據的原句，沒有才看全文。推出不只一個日期就是未知，不猜。"""
    day = _published_day(published) if published else None
    if day is None:
        return None
    for source in (quote, text):
        found = {_day_of_month(day, int(m.group(1))) if m.group(1) else day - timedelta(days=_DAY_WORDS[m.group()])
                 for m in _DAY.finditer(_normalise_text(source))}
        if found:
            d = found.pop() if len(found) == 1 else None
            return d.isoformat() if d else None
    return None


def accident_time(text: str, quote):
    """HH:MM（下午、傍晚、晚上、晚間的 1～11 時加 12），沒有時刻就是時段的詞；先看原句。只記下，不比對。"""
    for source in (quote, text):
        norm = _normalise_text(source)
        m = _CLOCK.search(norm)
        if m:
            hour = int(m.group(2)) + (12 if m.group(1) in _PM and int(m.group(2)) < 12 else 0)
            try:
                return dt_time(hour, int(m.group(3) or (30 if m.group(4) else 0))).strftime("%H:%M")
            except ValueError:
                pass
        m = _PART.search(norm)
        if m:
            return m.group()
    return None


def vehicles_in(text: str) -> list:
    out = []
    for m in _VEHICLE.finditer(_normalise_text(text)):
        if m.group() in VEHICLE_KINDS and m.group() not in out:
            out.append(m.group())
    return out


def _count(s: str):
    if s.isdigit():
        return int(s)
    try:
        return _cn_number(s.replace("兩", "二"))
    except KeyError:
        return None


def _one(pattern, norm: str):
    counts = {_count(next(g for g in m.groups() if g)) for m in pattern.finditer(norm)}
    return counts.pop() if len(counts) == 1 else None


def casualties_in(text: str) -> tuple:
    """(死亡, 受傷)：全文寫到的數字都相同才算，不同就是未知；死亡沒有數字、但寫了「不治」這類詞算 1。"""
    norm = _normalise_text(text)
    deaths = _one(_DEATHS, norm) if _DEATHS.search(norm) else (1 if _DIED.search(norm) else None)
    return deaths, _one(_INJURIES, norm)


def accident_facts(text: str, quote, published) -> dict:
    deaths, injuries = casualties_in(text or "")
    return {"date": accident_date(text or "", quote, published), "time": accident_time(text or "", quote),
            "vehicles": vehicles_in(text or ""), "deaths": deaths, "injuries": injuries}


# ── 比對（data-model.md「比對結果」） ───────────────────────────────────────

def place_has(place: str, location: dict) -> bool:
    """發生地點含每一條路名；縣市、區取得到時也要含。兩邊都先正規化（台臺、段的數字）。"""
    norm = normalize_road(place)
    return all(normalize_road(w) in norm for w in (*location["roads"], location["city"], location["district"]) if w)


def vehicle_check(vehicles: list, parties: list) -> str:
    """新聞寫到的每個車種詞都對得到某個當事者才 ok；有一個對不到是 differs；沒寫、或詞不在對照表上是 unknown。"""
    results = set()
    for word in vehicles:
        targets = VEHICLE_KINDS.get(word)
        if targets is None:
            results.add("unknown")
        else:
            hit = any(p["kind"] == t or p["kind"].startswith(t + "/") for p in parties for t in targets)
            results.add("ok" if hit else "differs")
    return next((r for r in ("differs", "unknown") if r in results), "ok" if results else "unknown")


def casualty_check(deaths, injuries, event: dict) -> str:
    written = [(n, event[k]) for n, k in ((deaths, "deaths"), (injuries, "injuries")) if n is not None]
    if not written:
        return "unknown"
    return "ok" if all(n == m for n, m in written) else "differs"


def compare(accident: dict, police: dict) -> dict:
    """一件事故對一份資料：日期與地點縮小候選，只有一件、四項都 ok 才是 matched。"""
    out = {"dataset": police["dataset"], "status": "mismatched", "checks": {}, "candidates": 0, "event": None}
    day = accident["date"]
    if day is None:
        return {**out, "checks": {"date": "unknown"}}
    if day > police["latest"]:
        return {**out, "status": "no_record"}
    same_place = [e for e in police["records"] if place_has(e["place"], accident["location"])]
    found = [e for e in same_place if e["date"] == day]
    if not found:
        return {**out, "checks": {"date": "differs", "road": "ok"} if same_place else {"road": "differs"}}
    if len(found) > 1:
        return {**out, "status": "multiple", "checks": {"date": "ok", "road": "ok"}, "candidates": len(found)}
    event = found[0]
    checks = {"date": "ok", "road": "ok", "vehicle": vehicle_check(accident["vehicles"], event["parties"]),
              "casualty": casualty_check(accident["deaths"], accident["injuries"], event)}
    matched = all(v == "ok" for v in checks.values())
    return {**out, "status": "matched" if matched else "mismatched", "checks": checks, "candidates": 1,
            "event": event if matched else None}


def mismatch_kind(match: dict) -> str:
    """對不上拆兩個數（SC-003）：有 differs 是有欄位不符，只有 unknown 是只有欄位未知。"""
    return "mismatched_differs" if "differs" in match["checks"].values() else "mismatched_unknown_only"
