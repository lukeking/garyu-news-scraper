"""`src/term_consistency.py`：詞根怎麼比對、附給模型什麼、新詞怎麼分類。案例取自 2026-12-21 的術語庫。"""
import os
import sys

import pytest

_REPO = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, _REPO)

from src import term_consistency as tc  # noqa: E402

KB = {"パーティ": "隊伍", "ジョブ": "職業", "エーテル": "乙太", "FC": "公會", "アクション": "技能"}
_CONTRACT = os.path.join(_REPO, "specs", "024-auto-kb-term-quality", "contracts", "auto-kb-prompt.md")
HEAD = "已收錄的詞根（上面有些待翻譯術語含這些詞）：組詞時沿用這些詞的既有譯法。"
TAIL = ("新詞裡的那一段跟詞根不是同一個詞，或官方譯名沒沿用時，照實際意思或官方譯，"
        '並在那一項加 "deviation_reason"，寫一句理由；沿用時不要加這個欄位。')


def _row(jp, tw, notes="", auto=False):
    return {"jp_term": jp, "tw_term": tw, "notes": notes, "auto_generated": auto}


def _section(terms, rows):
    return tc.base_terms_section(tc.attached_bases(terms, rows))


def _answer(jp, tw, reason=""):
    return {"jp_term": jp, "tw_term": tw, "deviation_reason": reason}


def _states(answers, kb=KB, exceptions=None):
    return [(c.jp, c.state, c.missed) for c in tc.check_new_terms(answers, kb, exceptions or {})]


# ── 哪些詞算詞根 ───────────────────────────────────────────────

def test_base_terms_longest_first_and_only_contained():
    kb = {**KB, "パーティ募集": "招募板"}
    assert tc.base_terms_for("パーティ募集リスト", kb) == [("パーティ募集", "招募板")]
    assert tc.base_terms_for("リミテッドジョブ", kb) == [("ジョブ", "職業")]
    assert tc.base_terms_for("オメガ", kb) == []


def test_term_is_not_its_own_base():
    assert tc.base_terms_for("パーティ", KB) == []


def test_single_character_base_is_ignored():
    assert tc.base_terms_for("極ゼロムス", {"極": "極"}) == []


def test_ascii_base_must_match_whole_word():
    assert tc.base_terms_for("FCハウス", KB) == [("FC", "公會")]
    assert tc.base_terms_for("FCX", KB) == []
    assert tc.base_terms_for("XFC", KB) == []
    assert tc.base_terms_for("FC2", KB) == [] and tc.base_terms_for("2FC", KB) == []


# ── 使用情境：人工列 notes 的第一句（FR-002、FR-003）──────────────

@pytest.mark.parametrize("notes, usage", [
    ("一組玩家。最多 8 人。", "一組玩家"),
    ("一組玩家", "一組玩家"),
    (" 一組玩家 。2026-12-20 審過。", "一組玩家"),
    ("EN 直查得到的系統名。", "EN 直查得到的系統名"),
    ("2.0 的主題標題。", "2.0 的主題標題"),
    ("改名自 2026-12-20。", "改名自 2026-12-20"),
    ("系統名【舊稱】。", "系統名【舊稱】"),
    ("2026 年改版後的名稱。", "2026 年改版後的名稱"),
    ("2026-12 起的活動。", "2026-12 起的活動"),
], ids=["first-of-two", "no-full-stop", "padded", "not-only-lookup", "starts-with-number", "date-inside", "bracket-inside",
        "year-only", "year-and-month"])
def test_human_base_carries_the_first_sentence_of_its_notes(notes, usage):
    assert f"- パーティ → 隊伍（{usage}）\n" in _section(["パーティリスト"], [_row("パーティ", "隊伍", notes)])


@pytest.mark.parametrize("notes", [
    "", "  ", None, "。後面才有字", "EN 直查", "EN 直查。7.0 起", "⚠️ 待確認。一組玩家。", "⚠ 待確認。",
    "2026-12-20 審過。一組玩家。", "【系統】一組玩家。",
], ids=["empty", "blank", "none", "empty-first-sentence", "lookup-only", "lookup-then-more", "warning-sign",
        "warning-sign-without-selector", "date", "bracket"])
def test_human_base_without_a_usable_first_sentence_has_only_its_translation(notes):
    assert "- パーティ → 隊伍\n" in _section(["パーティリスト"], [_row("パーティ", "隊伍", notes)])


def test_auto_generated_base_has_only_its_translation():
    assert "- エーテル → 乙太\n" in _section(["エーテルチェア"], [_row("エーテル", "乙太", "模型寫的一句。", auto=True)])


@pytest.mark.parametrize("extra", [{}, {"auto_generated": None}], ids=["missing", "none"])
def test_a_row_that_does_not_say_it_is_human_has_only_its_translation(extra):
    row = {"jp_term": "パーティ", "tw_term": "隊伍", "notes": "一組玩家。", **extra}
    assert "- パーティ → 隊伍\n" in _section(["パーティリスト"], [row])


NO_USAGE = [
    ({"auto_generated": True}, "自動列"), ({"auto_generated": None}, "沒標是不是人工列"), ({"notes": "  "}, "notes 空白"),
    ({"notes": "。後面才有字"}, "第一句是空的"), ({"notes": "EN 直查。7.0 起"}, "第一句是「EN 直查」"),
    ({"notes": "2026-12-20 審過。一組玩家。"}, "第一句是紀錄"),
]


@pytest.mark.parametrize("change, why", NO_USAGE, ids=["auto", "unmarked", "blank", "empty-first", "lookup", "record"])
def test_a_base_without_usage_says_why(change, why):
    [base] = tc.attached_bases(["パーティリスト"], [{**_row("パーティ", "隊伍", "一組玩家。"), **change}])
    assert (base.usage, base.no_usage) == ("", why)


def test_a_base_with_usage_has_no_reason():
    [base] = tc.attached_bases(["パーティリスト"], [_row("パーティ", "隊伍", "一組玩家。")])
    assert (base.usage, base.no_usage) == ("一組玩家", "")


def test_the_reasons_are_the_ones_the_contract_lists():
    with open(_CONTRACT, encoding="utf-8") as f:
        [line] = [ln.strip() for ln in f if ln.startswith("原因是這六個之一：")]
    assert sorted(line.rstrip("。").split("：", 1)[1].split("、")) == sorted(why for _, why in NO_USAGE)


# ── 詞根段（FR-001、FR-004，字面照 contracts/auto-kb-prompt.md）─────

def test_section_text_is_the_contract_block():
    rows = [_row("フェイス", "信賴系統", "帶 NPC 隊友進地下城；舊稱 Trust（トラスト）。7.0 起。"),
            _row("エーテル", "乙太", "模型寫的。", auto=True), _row("パーティ", "隊伍", "一組玩家。"),
            _row("ジョブ", "職業"), _row("フェイスアクセサリー", "臉部配件"), _row("アクション", "技能", "用不到。")]
    text = _section(["パーティリスト", "リミテッドジョブ", "エーテルチェア", "フェイスタオル", "パーティ編成"], rows)
    assert text == (
        f"\n{HEAD}\n"
        "- エーテル → 乙太\n"
        "- パーティ → 隊伍（一組玩家）\n"
        "  已知不適用：パーティ募集（系統專稱；招募功能的專稱，繁中官方名「隊員招募」）\n"
        "- フェイス → 信賴系統（帶 NPC 隊友進地下城；舊稱 Trust（トラスト））\n"
        "  已知不適用：フェイスアクセサリー → 臉部配件（都是專有名詞；這裡的 フェイス 是臉部，不是信賴系統）\n"
        "  已知不適用：フェイスペイント（都是專有名詞；這裡的 フェイス 是臉部，不是信賴系統）\n"
        "- ジョブ → 職業\n"
        f"{TAIL}\n"
    )


def test_only_the_longest_of_nested_bases_is_attached():
    rows = [_row("パーティ", "隊伍"), _row("パーティ募集", "隊員招募"), _row("ジョブ", "職業")]
    assert [b.jp for b in tc.attached_bases(["パーティ募集リスト"], rows)] == ["パーティ募集"]


def test_no_base_means_no_section():
    assert tc.attached_bases(["オメガ"], [_row("パーティ", "隊伍", "一組玩家。")]) == []
    assert tc.base_terms_section([]) == ""


# ── 已確認的例外表（FR-004、FR-013）─────────────────────────────

def _contract_exceptions():
    path = os.path.join(_REPO, "specs", "024-auto-kb-term-quality", "contracts", "auto-kb-prompt.md")
    with open(path, encoding="utf-8") as f:
        section = f.read().split("## 已確認的例外")[1].split("\n## ")[0]
    rows = [[c.strip() for c in ln.strip("|").split("|")] for ln in section.splitlines() if ln.startswith("|")][2:]
    table, above = {}, None
    for new, base, kind, reason in rows:
        above = above if reason == "同上" else reason
        table[(new, base)] = (kind, above)
    return table


def test_exception_table_holds_every_pair_of_the_contract_with_its_kind_and_reason():
    contract = _contract_exceptions()
    assert len(contract) == 10
    assert {pair: tc.CONFIRMED_EXCEPTIONS.get(pair) for pair in contract} == contract


def test_every_exception_has_a_kind_and_a_reason_of_its_own_and_contains_its_base():
    for (new, base), (kind, reason) in tc.CONFIRMED_EXCEPTIONS.items():
        assert kind.strip() and reason.strip() and "同上" not in reason, (new, base)
        assert tc.base_terms_for(new, {base: "譯名"}) == [(base, "譯名")], (new, base)


# 這個與下一個測試的譯名、名字相近的那個詞根（ギルド、極討滅戦、討伐、ブランド）是為測試造的，不取自 2026-12-21 的術語庫；例外的配對取自 CONFIRMED_EXCEPTIONS
def test_a_base_that_contains_an_excepted_base_shows_no_exception():
    assert _section(["ギルドハウス"], [_row("ギルド", "行會")]) == f"\n{HEAD}\n- ギルド → 行會\n{TAIL}\n"


# 名字相近的兩個詞根同時附上，例外只在名字完全相等的那一個底下
@pytest.mark.parametrize("similar, base, new_term", [
    ("ギルド", "ギル", "ギルドリーブ"), ("極討滅戦", "討滅戦", "極討滅戦"),
    ("討伐", "討伐戦", "絶討伐戦"), ("ブランド", "ヒルディブランド", "ヒルディブランド冒険譚"),
], ids=["starts-with-it", "ends-with-it", "is-its-start", "is-its-end"])
def test_an_exception_is_attached_only_to_the_base_with_exactly_its_name(similar, base, new_term):
    attached = tc.attached_bases([f"{similar}リスト", f"{base}リスト"], [_row(similar, "譯名甲"), _row(base, "譯名乙")])
    assert {b.jp: [new for new, *_ in b.exceptions] for b in attached} == {similar: [], base: [new_term]}


# ── 新詞的分類（FR-006）────────────────────────────────────────

def test_a_new_term_without_a_base_is_not_listed():
    assert _states([_answer("オメガ", "歐米茄")]) == []


def test_translation_with_base_translation_or_original_follows():
    answers = [_answer("パーティリスト", "隊伍列表"), _answer("アクションスピード", "アクションスピード"), _answer("FCハウス", "FC房屋")]
    assert _states(answers) == [("FCハウス", tc.FOLLOWED, []), ("アクションスピード", tc.FOLLOWED, []),
                                ("パーティリスト", tc.FOLLOWED, [])]


def test_a_missed_base_is_explained_only_when_the_model_wrote_a_reason():
    answers = [_answer("パーティリスト", "小隊列表"), _answer("パーティ編成", "小隊編成", " \n"),
               _answer("エーテルチェア", "以太椅", " 官方譯名 ")]
    assert _states(answers) == [
        ("エーテルチェア", tc.EXPLAINED, [("エーテル", "乙太")]),
        ("パーティリスト", tc.UNEXPLAINED, [("パーティ", "隊伍")]),
        ("パーティ編成", tc.UNEXPLAINED, [("パーティ", "隊伍")])]
    assert [(c.tw, c.reason) for c in tc.check_new_terms(answers, KB, {})] == [
        ("以太椅", "官方譯名"), ("小隊列表", ""), ("小隊編成", "")]


def test_a_reason_does_not_turn_a_followed_base_into_a_deviation():
    assert _states([_answer("パーティリスト", "隊伍列表", "多寫的理由")]) == [("パーティリスト", tc.FOLLOWED, [])]


def test_a_term_with_two_bases_is_one_item_and_names_only_the_missed_ones():
    assert _states([_answer("ジョブアクション", "職業招式")]) == [("ジョブアクション", tc.UNEXPLAINED, [("アクション", "技能")])]
    assert _states([_answer("ジョブアクション", "專職招式")]) == [
        ("ジョブアクション", tc.UNEXPLAINED, [("アクション", "技能"), ("ジョブ", "職業")])]


def test_base_from_same_batch_counts():
    answers = [_answer("ホットバー", "熱鍵欄"), _answer("ホットバー設定", "快捷列設定")]
    assert _states(answers, {}) == [("ホットバー設定", tc.UNEXPLAINED, [("ホットバー", "熱鍵欄")])]


def test_exception_pair_is_excepted_and_other_bases_still_count():
    exceptions = {("エーテルチェア", "エーテル"): ("類別", "理由")}
    assert _states([_answer("エーテルチェア", "以太椅")], exceptions=exceptions) == [("エーテルチェア", tc.EXCEPTED, [])]
    assert _states([_answer("エーテルチェア", "以太椅")]) == [("エーテルチェア", tc.UNEXPLAINED, [("エーテル", "乙太")])]
    kb = {**KB, "チェア": "座椅"}
    assert _states([_answer("エーテルチェア", "以太椅")], kb, exceptions) == [("エーテルチェア", tc.UNEXPLAINED, [("チェア", "座椅")])]
    assert _states([_answer("エーテルチェア", "以太座椅")], kb, exceptions) == [("エーテルチェア", tc.FOLLOWED, [])]


def test_the_confirmed_exceptions_are_the_default():
    [checked] = tc.check_new_terms([_answer("フェイスペイント", "臉部彩繪")], {"フェイス": "信賴系統"})
    assert (checked.state, checked.missed) == (tc.EXCEPTED, [])
