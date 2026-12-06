"""事故地點的定位（spec 021 片 2）：從新聞內文找路口或路段，附依據的原句；分不開或沒寫就定位不到，不猜。
欄位與規則見 specs/021-accident-site-evidence/data-model.md「地點」；正式管線不 import 這個模組（FR-007）。"""
import re
import unicodedata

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
    """緊貼在路名前面的縣市與區；不緊貼就是 None。"""
    district = None
    m = re.search(rf"[{_CJK}]{{1,2}}[區鄉鎮]$", prefix)
    if m:
        district = m.group()
        if len(district) == 3 and (district[0] in "市縣" or district[0] in _CUT_CHARS):
            district = district[1:]
        prefix = prefix[:len(prefix) - len(district)]
    m = re.search(rf"[{_CJK}]{{2}}[市縣]$", prefix)
    return (m.group() if m else None), district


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
