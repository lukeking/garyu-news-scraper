"""術語庫的詞根一致性：新詞的原文含既有詞根（パーティリスト 含 パーティ）時，譯名要沿用詞根的譯法。
auto-KB 在生成前用 `attached_bases` 與 `base_terms_section` 把詞根附進 prompt，生成後用 `check_new_terms` 分類。
"""
import re
from typing import NamedTuple

# 確認過的例外：(新詞, 詞根) → (類別, 理由)。官方譯名本來就沒沿用詞根，或兩者只是同形（フェイス＝Faith 與 face），就列在這裡。
# 理由會送給模型，每一組各自寫全；與 `scripts/auto_kb.py` 的 TW_NORMALISATION 同一個標準。
CONFIRMED_EXCEPTIONS: dict[tuple[str, str], tuple[str, str]] = {
    ("Hildibrand Adventures", "Hildibrand"): ("玩家俗稱", "事件屋是玩家間的俗稱；照人名譯讀起來像新聞稿"),
    ("ヒルディブランド冒険譚", "ヒルディブランド"): ("玩家俗稱", "事件屋是玩家間的俗稱；照人名譯讀起來像新聞稿"),
    ("新生エオルゼア", "エオルゼア"): ("慣用簡稱", "2.0 的主題標題，跟世界名 エオルゼア 不是同一個詞"),
    ("ギルドリーブ", "ギル"): ("切錯字", "開頭是 ギルド，不是貨幣 ギル"),
    ("パーティ募集", "パーティ"): ("系統專稱", "招募功能的專稱，繁中官方名「隊員招募」"),
    ("フェイスアクセサリー", "フェイス"): ("都是專有名詞", "這裡的 フェイス 是臉部，不是信賴系統"),
    ("フェイスペイント", "フェイス"): ("都是專有名詞", "這裡的 フェイス 是臉部，不是信賴系統"),
    ("アライアンスレイド", "レイド"): ("玩家慣稱", "玩家慣稱「24人本」"),
    ("絶討伐戦", "討伐戦"): ("都是專有名詞", "兩邊都是固定名稱"),
    ("極討滅戦", "討滅戦"): ("都是專有名詞", "兩邊都是固定名稱"),
}

# 新詞對詞根的四種狀態；EXCEPTED 是含的詞根全都在例外表裡，不算進三種回報
FOLLOWED, EXPLAINED, UNEXPLAINED, EXCEPTED = "沿用", "有理由", "沒理由", "例外"

_MIN_BASE_LEN = 2
_ASCII_WORD = r"[A-Za-z0-9]"
_NO_CONTEXT = "EN 直查"
_RECORD_HEAD = re.compile(r"⚠|\d{4}-\d{2}-\d{2}|【")


class AttachedBase(NamedTuple):
    """附給模型的一個詞根。usage 空字串＝不附使用情境，原因在 no_usage；exceptions 每一組是（新詞, 譯名或空字串, 類別, 理由）。"""
    jp: str
    tw: str
    usage: str
    no_usage: str
    exceptions: list[tuple[str, str, str, str]]


class CheckedTerm(NamedTuple):
    """含詞根的一個新詞。missed 是沒沿用的（詞根, 詞根譯名），確認過的例外不在裡面。"""
    jp: str
    tw: str
    state: str
    missed: list[tuple[str, str]]
    reason: str


def _contains(term: str, base: str) -> bool:
    """純 ASCII 的詞根要整個字對上，`EX` 不算在 `EXTRA` 裡。"""
    if not base.isascii():
        return base in term
    return re.search(rf"(?<!{_ASCII_WORD}){re.escape(base)}(?!{_ASCII_WORD})", term) is not None


def base_terms_for(term: str, kb: dict[str, str]) -> list[tuple[str, str]]:
    """`term` 含的既有詞根（jp, tw），長的在前；被另一個相符詞根包住的短詞根不列。"""
    found = [b for b in kb if b != term and len(b) >= _MIN_BASE_LEN and _contains(term, b)]
    maximal = [b for b in found if not any(b != o and b in o for o in found)]
    return [(b, kb[b]) for b in sorted(maximal, key=lambda b: (-len(b), b))]


def _usage_context(row: dict) -> tuple[str, str]:
    """（人工列 notes 的第一句，不含「。」, ""）；不附的時候是（"", 原因），原因的字面列在 contracts/auto-kb-prompt.md。"""
    auto = row.get("auto_generated")
    if auto is not False:
        return "", "自動列" if auto is True else "沒標是不是人工列"
    notes = (row.get("notes") or "").strip()
    first = notes.split("。", 1)[0].strip()
    if not first:
        return "", "第一句是空的" if notes else "notes 空白"
    if first == _NO_CONTEXT:
        return "", "第一句是「EN 直查」"
    if _RECORD_HEAD.match(first):
        return "", "第一句是紀錄"
    return first, ""


def attached_bases(terms: list[str], kb_rows: list[dict]) -> list[AttachedBase]:
    """待翻譯術語含的詞根，每個一次，長的在前、同長照字序；kb_rows 是術語庫的列（jp、tw、notes、auto_generated）。"""
    rows = {str(r["jp_term"]): r for r in kb_rows}
    kb = {jp: str(r["tw_term"]) for jp, r in rows.items()}
    found = {pair for t in terms for pair in base_terms_for(t, kb)}
    return [
        AttachedBase(jp, tw, *_usage_context(rows[jp]), [
            (new, kb.get(new, ""), kind, reason)
            for (new, base), (kind, reason) in CONFIRMED_EXCEPTIONS.items() if base == jp
        ])
        for jp, tw in sorted(found, key=lambda p: (-len(p[0]), p[0]))
    ]


def base_terms_section(bases: list[AttachedBase]) -> str:
    """接在 auto-KB prompt 後面的詞根段；沒有詞根時回空字串。"""
    if not bases:
        return ""
    lines = ["", "已收錄的詞根（上面有些待翻譯術語含這些詞）：組詞時沿用這些詞的既有譯法。"]
    for b in bases:
        lines.append(f"- {b.jp} → {b.tw}" + (f"（{b.usage}）" if b.usage else ""))
        for new, tw, kind, reason in b.exceptions:
            shown = f"{new} → {tw}" if tw else new
            lines.append(f"  已知不適用：{shown}（{kind}；{reason}）")
    lines.append(
        "新詞裡的那一段跟詞根不是同一個詞，或官方譯名沒沿用時，照實際意思或官方譯，"
        '並在那一項加 "deviation_reason"，寫一句理由；沿用時不要加這個欄位。'
    )
    return "\n".join(lines) + "\n"


def check_new_terms(
    answers: list[dict], kb: dict[str, str], exceptions: dict[tuple[str, str], tuple[str, str]] | None = None,
) -> list[CheckedTerm]:
    """含詞根的新詞各一項，依新詞排序。譯名含詞根的譯法或詞根原文就算沿用；同一批的新詞也當詞根。"""
    exceptions = CONFIRMED_EXCEPTIONS if exceptions is None else exceptions
    new_terms = {a["jp_term"]: a["tw_term"] for a in answers}
    out = []
    for a in sorted(answers, key=lambda a: a["jp_term"]):
        jp, tw, reason = a["jp_term"], a["tw_term"], a["deviation_reason"].strip()
        bases = base_terms_for(jp, {**kb, **new_terms})
        if not bases:
            continue
        counted = [(base, base_tw) for base, base_tw in bases if (jp, base) not in exceptions]
        missed = [(base, base_tw) for base, base_tw in counted if base_tw not in tw and base not in tw]
        if missed:
            state = EXPLAINED if reason else UNEXPLAINED
        else:
            state = FOLLOWED if counted else EXCEPTED
        out.append(CheckedTerm(jp, tw, state, missed, reason))
    return out
