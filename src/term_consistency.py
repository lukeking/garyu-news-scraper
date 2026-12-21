"""術語庫的詞根一致性：新詞的原文含既有詞根（パーティリスト 含 パーティ）時，譯名要沿用詞根的譯法。
auto-KB 在生成前用 `base_terms_for` 把詞根放進 prompt，生成後用 `find_mismatches` 檢查。
"""
import re

# 確認過的例外：(新詞, 詞根)。官方譯名本來就沒沿用詞根，或兩者只是同形（フェイス＝Faith 與 face），就列在這裡。
# 每一列附出處或理由，與 `scripts/auto_kb.py` 的 TW_NORMALISATION 同一個標準。
CONFIRMED_EXCEPTIONS: frozenset[tuple[str, str]] = frozenset()

_MIN_BASE_LEN = 2
_ASCII_WORD = r"[A-Za-z0-9]"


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


def prompt_block(terms: list[str], kb: dict[str, str]) -> str:
    """給 auto-KB prompt 的「已收錄的詞根」段；沒有任何詞含既有詞根時回空字串。"""
    pairs = sorted({p for t in terms for p in base_terms_for(t, kb)}, key=lambda p: (-len(p[0]), p[0]))
    if not pairs:
        return ""
    lines = "\n".join(f"{jp} → {tw}" for jp, tw in pairs)
    return (
        "\n已收錄的詞根（上面有些待翻譯術語含這些詞）：組詞時沿用這些詞的既有譯法；"
        "官方譯名確實沒沿用時照官方，並在 notes 寫出處。\n" + lines + "\n"
    )


def find_mismatches(
    new_terms: dict[str, str], kb: dict[str, str], exceptions: frozenset[tuple[str, str]] | None = None,
) -> list[tuple[str, str, str, str]]:
    """譯名裡沒有詞根的譯法、也沒有詞根原文的新詞：(新詞, 新譯名, 詞根, 詞根譯名)，依新詞排序。"""
    exceptions = CONFIRMED_EXCEPTIONS if exceptions is None else exceptions
    bases = {**kb, **new_terms}
    out = []
    for jp in sorted(new_terms):
        tw = new_terms[jp]
        for base, base_tw in base_terms_for(jp, bases):
            if (jp, base) in exceptions or not base_tw or base_tw in tw or base in tw:
                continue
            out.append((jp, tw, base, base_tw))
    return out
