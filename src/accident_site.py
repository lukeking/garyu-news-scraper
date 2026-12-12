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
           "道路障礙-視距品質名稱", "道路障礙-視距名稱", "光線名稱",
           "事故類型及型態大類別名稱", "事故類型及型態子類別名稱")  # 事故類型給紀錄區塊用（已定 2026-12-12）
POLICE_COLUMNS = (*_KEY, "經度", "緯度", "死亡受傷人數", "肇因研判子類別名稱-主要", *_PARTY, *_FIELDS)
_PACKAGING = {"file.csv", "manifest.csv", "schema-file.csv"}  # data.gov.tw 打包附的說明檔，不是資料
_YEAR = re.compile(r"[0-9]{4}")  # 只剩第一欄、又是發生年度的列是截斷，不是頁尾
_FORMATS = {"發生日期": re.compile(r"[0-9]{8}"), "發生時間": re.compile(r"[0-9]{6}"),
            "死亡受傷人數": re.compile(r"死亡([0-9]+);受傷([0-9]+)")}


class PoliceRefused(Exception):
    """這一份資料不接（FR-012）；訊息就是印出來的原因。"""


def _police_files(path: str) -> tuple:
    """([(檔名, 開檔函式)], [略過的說明檔])：目錄往下找 .csv 與 .zip，ZIP 讀裡面的 .csv；同名的資料檔出現兩次就拒讀。"""
    paths = sorted(os.path.join(d, f) for d, _, fs in os.walk(path) for f in fs) if os.path.isdir(path) else [path]
    found = []
    for p in paths:
        if p.lower().endswith(".zip"):
            z = zipfile.ZipFile(p)
            found += [(n, f"{os.path.basename(p)}/{n}", lambda z=z, n=n: io.TextIOWrapper(z.open(n), encoding="utf-8-sig",
                                                                                          newline=""))
                      for n in z.namelist() if n.lower().endswith(".csv")]
        elif p.lower().endswith(".csv"):
            found.append((p, os.path.basename(p), lambda p=p: open(p, encoding="utf-8-sig", newline="")))
    files, skipped, seen = [], [], set()
    for name, shown, opener in found:
        name = os.path.basename(name)
        if name in _PACKAGING:
            skipped.append(shown)
            continue
        if name in seen:
            raise PoliceRefused(f"同一個檔讀到兩次：{name}")
        seen.add(name)
        files.append((name, opener))
    if not files:
        raise PoliceRefused(f"沒有資料檔（.csv 或 .zip）：{path}")
    return files, skipped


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


def _rows(name: str, f, tally: dict):
    reader = csv.DictReader(f)
    missing = [c for c in POLICE_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise PoliceRefused(f"缺欄位 {'、'.join(missing)}")
    for n, row in enumerate(reader, 2):
        rest = [row[k] for k in reader.fieldnames[1:]] + row.get(None, [])
        if not any(rest) and not _YEAR.fullmatch(row[reader.fieldnames[0]] or ""):
            tally["footers"] += 1  # 頁尾（資料提供日期、事故類別）只有第一欄有值；年度檔的頁尾比表頭少一欄
            continue
        if None in rest or None in row:
            width = len(reader.fieldnames) + len(row.get(None, [])) - rest.count(None)
            raise PoliceRefused(f"{name} 第 {n} 列有 {width} 欄，表頭有 {len(reader.fieldnames)} 欄")
        for col, pattern in _FORMATS.items():
            if not pattern.fullmatch(row[col]):
                raise PoliceRefused(f"{name} 第 {n} 列的 {col} 不是預期的格式：{row[col]}")
        yield row


def read_police(dataset: str, path: str, keep=None) -> dict:
    """每個當事者一列，用發生日期＋發生時間＋發生地點併成一件；keep(發生地點) 為假的件只計數、不留。
    最新一期是資料裡最晚的發生日期（11-08 下載的 A2 10 月檔只到 10-18，期別看不出來）。同一件的死傷或主要肇因不一致時取第一列。"""
    try:
        files, skipped = _police_files(path)
    except (OSError, zipfile.BadZipFile) as e:
        raise PoliceRefused(f"讀不了 {path}：{e}") from e
    rows, dates, events, firsts, conflicts, tally = 0, set(), {}, {}, set(), {"footers": 0}
    for name, opener in files:
        try:
            with opener() as f:
                for row in _rows(name, f, tally):
                    rows += 1
                    dates.add(row["發生日期"])
                    key = tuple(row[k] for k in _KEY)
                    first = (row["死亡受傷人數"], row["肇因研判子類別名稱-主要"])
                    if key not in events:
                        events[key] = _event(dataset, row) if keep is None or keep(row["發生地點"]) else None
                        firsts[key] = first
                    elif firsts[key] != first:
                        conflicts.add(key)
                    if events[key] is not None:
                        events[key]["parties"].append(_party(row))
        except (OSError, UnicodeDecodeError, csv.Error, zipfile.BadZipFile, zlib.error, EOFError) as e:
            raise PoliceRefused(f"讀不了 {name}：{e}") from e
    if not rows:
        raise PoliceRefused("沒有資料列")
    first, last = (f"{d[:4]}-{d[4:6]}-{d[6:]}" for d in (min(dates), max(dates)))
    for key in conflicts:
        if events[key] is not None:
            events[key]["conflict"] = True
    records = [e for e in events.values() if e is not None]
    for e in records:
        e["period"] = f"{first}～{last}"
    return {"dataset": dataset, "period": f"{first}～{last}", "earliest": first, "latest": last, "rows": rows,
            "events": len(events), "records": records, "footers": tally["footers"], "skipped": skipped,
            "conflicts": len(conflicts)}


# ── 警方紀錄區塊（片 4，contracts/police-record-block.md） ─────────────────────

# data.gov.tw 的資料集標題與編號（2026-12-12 讀）；年度那一份的名稱帶年份，換年度時一起換
POLICE_SOURCES = {"a1_realtime": ("即時交通事故資料(A1類)", "12818"), "a2_monthly": ("即時交通事故資料(A2類)", "13139"),
                  "yearly": ("114年傷亡道路交通事故資料", "177136")}
_LANES = (("快車道或一般車道間", "車道劃分設施-分道設施-快車道或一般車道間名稱"), ("快慢車道間", "車道劃分設施-分道設施-快慢車道間名稱"),
          ("路面邊線", "車道劃分設施-分道設施-路面邊線名稱"))
_SURFACE = (("鋪裝", "路面狀況-路面鋪裝名稱"), ("狀態", "路面狀況-路面狀態名稱"), ("缺陷", "路面狀況-路面缺陷名稱"))
_SIGHT = (("品質", "道路障礙-視距品質名稱"), ("視距", "道路障礙-視距名稱"))
_DIM_LIGHT = "有照明未開啟或故障"  # 光線欄最常見的值，會被讀成照明故障（FR-010）
_DIM_LIGHT_NOTE = "（這是這一欄最常見的值，不表示照明故障）"
_CAUSE_HEADER = "警方肇因研判（警方的研判，不是直接證據）："


def _given(value: str) -> str:
    return value or "未載"


def _pair(fields: dict, prefix: str) -> str:
    """大類別／子類別；只有一欄有值就寫那一欄，兩欄都空寫未載。"""
    return "／".join(v for v in (fields[prefix + "大類別名稱"], fields[prefix + "子類別名稱"]) if v) or "未載"


def _labelled(fields: dict, items: tuple) -> str:
    return "，".join(f"{label} {_given(fields[column])}" for label, column in items)


def police_record_block(event: dict) -> str:
    """一件警方紀錄寫成交給分析的區塊（FR-010、FR-011）：值照原文，空值寫未載，只有日期時間改寫成 YYYY-MM-DD HH:MM。"""
    f, (name, number) = event["fields"], POLICE_SOURCES[event["dataset"]]
    light = _given(f["光線名稱"])
    site = (f"道路型態：{_pair(f, '道路型態')}；事故位置：{_pair(f, '事故位置')}；"
            f"號誌：{_given(f['號誌-號誌種類名稱'])}，{_given(f['號誌-號誌動作名稱'])}；速限：{_given(f['速限-第1當事者'])}；"
            f"分向設施：{_pair(f, '車道劃分設施-分向設施')}；分道設施：{_labelled(f, _LANES)}；路面：{_labelled(f, _SURFACE)}；"
            f"視距：{_labelled(f, _SIGHT)}；")
    lines = [f"【警方紀錄：內政部警政署 {name}（data.gov.tw {number}，{event['period']}），{event['date']} {event['time'][:5]}，"
             f"{_given(event['place'])}】", site, f"光線：{light}{_DIM_LIGHT_NOTE if light == _DIM_LIGHT else ''}；",
             f"事故類型：{_pair(f, '事故類型及型態')}；"]
    parties = list(enumerate(event["parties"], 1))
    lines += [f"當事者 {n}：{_given(p['kind'].replace('/', '／'))}（{_given(p['action'])}）" for n, p in parties]
    causes = [f"主要 {_given(event['main_cause'])}"] + [f"當事者 {n}（個別）{_given(p['cause'])}" for n, p in parties]
    return "\n".join(lines + [_CAUSE_HEADER + "；".join(causes)])


# ── 新聞事故的日期、時段、車種、死傷（research R6） ───────────────────────────

_TAIPEI = timezone(timedelta(hours=8))  # articles.published 存 UTC；台灣沒有日光節約
_DAY_WORDS = {"今天": 0, "今日": 0, "今晚": 0, "今早": 0, "今晨": 0, "昨天": 1, "昨日": 1, "昨晚": 1, "昨夜": 1, "昨早": 1,
              "昨晨": 1, "前天": 2}
_DAY = re.compile(r"[今昨前]\(([0-9]{1,2})\)日|"  # 今日新聞是媒體名；大前天、前天氣、今日本、昨日本不讀成日期詞
                  + "|".join(_DAY_WORDS).replace("今日", "今日(?!新聞|本)").replace("昨日", "昨日(?!本)")
                  .replace("前天", "(?<!大)前天(?!氣)"))
# 含報導用語的分句裡的日期詞是報導的時間，不是事故日期（已定 2026-12-06，詞表含同字異寫的公佈、發佈）
_REPORTING = re.compile("表示|指出|說明|說|調查|提醒|呼籲|了解|據悉|透露|證實|強調|發布|公布|公佈|發佈")
# 推不出日期的寫法：數字加「日」（今／昨／前（N）日除外）、N月N日、N號、N天前、前晚、週X、星期X、上週、上星期、上（個）月、
# 前日、日前、元旦、大前天，與分不出是不是日期詞的前天氣、今日本、昨日本（已定 2026-12-06；大前天與後三個是提案）
_VAGUE = re.compile(r"[0-9一二三四五六七八九十]+[日號]|[0-9一二兩三四五六七八九十]+天前|前晚|[週周][一二三四五六日末]|"
                    r"星期[一二三四五六日天]|上[週周]|上星期|上個?月|前日|日前|元旦|大前天|前天氣|今日本|昨日本")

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
_DEATHS = re.compile(rf"{_N}死(?!一生)|{_N}人(?:死亡|身亡|喪命|罹難|不治)|死亡{_N}人")
_INJURIES = re.compile(rf"{_N}(?:人)?(?:輕重|輕|重|受)?傷(?!亡)|受傷{_N}人")
_DIED = re.compile("不治|身亡|喪命|罹難|死亡車禍|當場死亡|宣告死亡")
_CLAUSE = re.compile(r"[^，,。；;！!？?\n]+")
_HEADS = re.compile(rf"{_N}[人名位]|雙雙")
_DEATH_WORD = re.compile(r"死亡|身亡|喪命|罹難|不治|[0-9一二兩三四五六七八九十]死(?!一生)")
_INJURY_WORD = re.compile("傷(?!亡)")
_STATS = re.compile("去年|前年|今年以來|今年已|累計|歷年|統計|年來|同期")  # 統計的分句不是這件事故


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


DATE_REASONS = {"no_published": "沒有發布時間", "bad_published": "發布時間讀不懂", "no_date_word": "沒有日期詞",
                "conflicting_dates": "日期詞衝突", "no_such_day": "上個月沒有那一天", "vague_date": "有推不出的日期寫法"}


def _media_name(norm: str) -> str:
    """標題行（第一行）最後一個「 - 」之後的字，就是 Google News 的媒體名；沒有「 - 」是空字串。"""
    head = norm.partition("\n")[0].rstrip()
    return head.rpartition(" - ")[2] if " - " in head else ""


def _without_media(norm: str, media: str) -> str:
    """每一行結尾（不看行尾空白）是媒體名的都去掉它：標題行，與摘要裡重複的標題（dea9c49-3，提案 2026-12-06）。"""
    return "\n".join(line.rstrip()[:-len(media)] if media and line.rstrip().endswith(media) else line
                     for line in norm.split("\n"))


def _days(s: str, day: date) -> list:
    return [_day_of_month(day, int(m.group(1))) if m.group(1) else day - timedelta(days=_DAY_WORDS[m.group()])
            for m in _DAY.finditer(s)]


def accident_date_reason(text: str, quote, published, source: str = "body") -> tuple:
    """(日期, 推不出的原因)：發布日（台北）加原句裡不含報導用語的分句的「今天」「昨（21）日」，沒有就是未知，不看別句；
    全文與原句的日期詞（報導分句也算）要推出同一天，全文有推不出的寫法也是未知，不猜（aa3bd77-2）。
    source 是 title_summary 時，標題行的媒體名在每一行的結尾都去掉；內文什麼都不去掉。"""
    if not published:
        return None, "no_published"
    day = _published_day(published)
    if day is None:
        return None, "bad_published"
    whole, norm = _normalise_text(text), _normalise_text(quote)
    if source == "title_summary":  # 只有退回的標題＋摘要第一行是標題（提案，2026-12-06）
        media = _media_name(whole)
        whole, norm = _without_media(whole, media), _without_media(norm, media)
    if any(_VAGUE.search(_DAY.sub("", s)) for s in (whole, norm)):  # 原句在第一行的「 - 」之後時不在 whole 裡
        return None, "vague_date"
    every = _days(whole, day) + _days(norm, day)
    if None in every:
        return None, "no_such_day"
    if len(set(every)) > 1:
        return None, "conflicting_dates"
    own = [d for clause in _CLAUSE.findall(norm) if not _REPORTING.search(clause) for d in _days(clause, day)]
    if not own:
        return None, "no_date_word"
    return own[0].isoformat(), None


def accident_date(text: str, quote, published):
    return accident_date_reason(text, quote, published)[0]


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


def _single(counts: set):
    return counts.pop() if len(counts) == 1 else None


def _settle(counts: set, loose: list, word: bool):
    """沒緊貼的人數全是 1 時當成一個 1 併進緊貼的數；有 2 以上（或雙雙）就未知；都沒有時，有死亡詞算 1。"""
    if any(n is None or n >= 2 for n in loose):
        return None
    counts = counts | ({1} if loose else set())
    return _single(counts) if counts else (1 if word else None)


def casualties_in(text: str) -> tuple:
    """(死亡, 受傷)：緊貼死傷詞的數字都相同才算；同一分句另有沒緊貼的人數（2人、兩名、雙雙）就是未知，全是一名、1人時算 1；
    死亡沒有數字、但寫了「不治」這類詞算 1。統計的分句（去年、累計…）不看。"""
    found, loose, died = {"deaths": set(), "injuries": set()}, {"deaths": [], "injuries": []}, False
    for clause in _CLAUSE.findall(_normalise_text(text)):
        if _STATS.search(clause):
            continue
        spans = []
        for kind, pattern in (("deaths", _DEATHS), ("injuries", _INJURIES)):
            for m in pattern.finditer(clause):
                found[kind].add(_count(next(g for g in m.groups() if g)))
                spans.append(m.span())
        heads = [2 if h.group() == "雙雙" else _count(h.group(1)) for h in _HEADS.finditer(clause)
                 if not any(a <= h.start() < b for a, b in spans)]
        for kind, word in (("deaths", _DEATH_WORD), ("injuries", _INJURY_WORD)):
            if heads and word.search(clause):
                loose[kind] += heads
        died = died or bool(_DIED.search(clause))
    return (_settle(found["deaths"], loose["deaths"], died),
            _settle(found["injuries"], loose["injuries"], False))


def accident_facts(text: str, quote, published, source: str = "body") -> dict:
    deaths, injuries = casualties_in(text or "")
    day, reason = accident_date_reason(text or "", quote, published, source=source)
    return {"date": day, "date_reason": reason, "time": accident_time(text or "", quote),
            "vehicles": vehicles_in(text or ""), "deaths": deaths, "injuries": injuries}


# ── 比對（data-model.md「比對結果」） ───────────────────────────────────────

_LEFT_EDGE = "(?:^|(?<= / )|(?<=[縣市區鄉鎮里村與]))"  # 與：警方有些路口寫成「A與B路口」
# 寧可漏接（8285921-3）：沒有路尾的路名（八德、信義）後面只能接方位加路尾，不能有數字（中正不是中正一路）；
# 新聞的路名沒寫巷弄時，地點裡那條路後面緊接「數字＋巷／弄」是那條巷，不是這條路
_BARE_TAIL = rf"[東西南北]?{_SUFFIX}"
_LANE = rf"(?:{_NUM}+段)?(?:[0-9]+(?:之|-)[0-9]+|[0-9一二三四五六七八九十百零〇]+)[巷弄]"  # 隔一個段、之或連字號的巷也算（提案）


def _road_in(road: str, norm: str) -> bool:
    tail = "" if _ROAD_END.search(road) else _BARE_TAIL
    lane = "" if re.search("[巷弄]", road) else f"(?!{_LANE})"
    return re.search(f"{_LEFT_EDGE}{re.escape(road)}(?={tail}{lane})", norm) is not None


def place_has(place: str, location: dict) -> bool:
    """發生地點含每一條路名，路名左邊是開頭、「 / 」、縣市區鄉鎮里村或「與」（區名、里名、新民生路不算）；縣市、區取得到時也要含。
    兩邊都先正規化（台臺、段的數字）。roads 是空的不算含任何地點（8285921-4）。"""
    norm = normalize_road(place)
    admin = [normalize_road(w) for w in (location["city"], location["district"]) if w]
    return (bool(location["roads"]) and all(_road_in(normalize_road(r), norm) for r in location["roads"])
            and all(w in norm for w in admin))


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
    """一件事故對一份資料：日期與地點縮小候選，只有一件、四項都 ok 才是 matched。
    剩下的那一件是併件不一致（conflict）時跟 2 件以上一樣是 multiple，不看車種與死傷（已定 2026-12-06）。"""
    out = {"dataset": police["dataset"], "status": "mismatched", "checks": {}, "candidates": 0, "event": None}
    day = accident["date"]
    if day is None:
        return {**out, "checks": {"date": "unknown"}}
    if day > police["latest"]:
        return {**out, "status": "no_record"}
    if day < police["earliest"]:
        return {**out, "checks": {"date": "unknown"}}
    same_place = [e for e in police["records"] if place_has(e["place"], accident["location"])]
    found = [e for e in same_place if e["date"] == day]
    if not found:
        return {**out, "checks": {"date": "differs", "road": "ok"} if same_place else {"road": "differs"}}
    if len(found) > 1 or found[0].get("conflict"):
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
