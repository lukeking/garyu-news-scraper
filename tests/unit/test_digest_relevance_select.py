"""Unit tests for digest_effective_pool / select_on_topic（spec 022 T010）與 select_included（T024）：
排除離題、從切題的照分數補到 max_articles、不拿離題稿補滿、觸發篇數不變；T024 起只選判收的，每篇排除的帶判定、原因與依據。"""
import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

import pytest

from src.topic_scoring import digest_effective_pool, select_digest_pool, select_included, select_on_topic
from tests.unit.test_digest_inclusion_judge import VERDICTS

_CFG = {"trigger_count": 10, "quality_floor": 0.18, "max_articles": 3}


def _art(idx, q):
    return {
        "link": f"https://example.com/{idx}",
        "title": f"文章{idx}",
        "major_category": "道安政策",
        "initial_quality_score": q,
        "source": f"來源{idx}",
        "published": "2026-12-01T00:00:00",
        "summary": f"摘要{idx}",
    }


def _effective(n):
    """已照分數排好的有效池：第 r 名的 link 是 /r。"""
    return [_art(r, round(0.80 - 0.05 * r, 2)) for r in range(1, n + 1)]


def _v(article, verdict, reason, title_only=False):
    return {"link": article["link"], "verdict": verdict, "reason": reason, "title_only": title_only}


def _links(articles):
    return [a["link"] for a in articles]


def _u(*ranks):
    return [f"https://example.com/{r}" for r in ranks]


# ── 有效池：品質分數 ≥ quality_floor、照分數降冪（select_digest_pool 內部用的同一份）──

def test_effective_pool_floor_inclusive_and_score_desc():
    pool_all = [_art(1, 0.25), _art(2, 0.40), _art(3, 0.18), _art(4, 0.10), _art(5, 0.33)]
    before = copy.deepcopy(pool_all)
    effective = digest_effective_pool(pool_all, _CFG)
    assert _links(effective) == _u(2, 5, 1, 3)
    assert pool_all == before
    assert effective is not pool_all


def test_effective_pool_reads_floor_from_cfg_with_default():
    pool_all = [_art(1, 0.25), _art(2, 0.40), _art(3, 0.18), _art(4, 0.10), _art(5, 0.33), _art(6, 0.17)]
    assert _links(digest_effective_pool(pool_all, {"quality_floor": 0.30})) == _u(2, 5)
    assert _links(digest_effective_pool(pool_all, {})) == _u(2, 5, 1, 3)


def test_effective_pool_missing_or_none_score_counts_as_zero():
    """沒有分數或分數是 None 的文章當 0 分：預設門檻下排除，門檻 0 時留下、排最後，不丟例外。"""
    no_key = {k: v for k, v in _art(3, 0).items() if k != "initial_quality_score"}
    pool_all = [_art(1, 0.25), _art(2, None), no_key, _art(4, 0.40)]
    assert _links(digest_effective_pool(pool_all, _CFG)) == _u(4, 1)
    assert _links(digest_effective_pool(pool_all, {"quality_floor": 0})) == _u(4, 1, 2, 3)


def test_select_digest_pool_selected_and_count_come_from_effective_pool():
    arts = [_art(i, q) for i, q in enumerate([0.21, 0.50, 0.05, 0.37, 0.18, 0.44], 1)]
    selected, pool_all, eff_count = select_digest_pool(arts, "道安政策", _CFG, set())
    effective = digest_effective_pool(pool_all, _CFG)
    assert eff_count == len(effective) == 5
    assert selected == effective[:3]
    assert _links(selected) == _u(2, 6, 4)


# ── 選材：排除離題、從切題的照分數補到 max_articles ─────────────────────────

def test_excludes_off_topic_and_refills_from_next_on_topic():
    """離題在第 2、3 名、max 3：選第 1、4、5 名。
    拿掉排除會選 1、2、3；拿掉補位只剩 1；不截 max 會多出 6。"""
    eff = _effective(6)
    verdicts = [
        _v(eff[0], "切題", "公路局公告新制"),
        _v(eff[1], "離題", "選戰新聞"),
        _v(eff[2], "離題", "企業公關"),
        _v(eff[3], "切題", "單一事故報導"),
        _v(eff[4], "切題", "警察局主辦宣導"),
        _v(eff[5], "切題", "國外交通政策"),
    ]
    selected, excluded = select_on_topic(eff, verdicts, 3)
    assert _links(selected) == _u(1, 4, 5)
    assert excluded == [
        {"article": eff[1], "reason": "選戰新聞", "title_only": False},
        {"article": eff[2], "reason": "企業公關", "title_only": False},
    ]


def test_on_topic_follow_score_order_from_unsorted_pool():
    pool_all = [_art(1, 0.22), _art(2, 0.61), _art(3, 0.35), _art(4, 0.48), _art(5, 0.19)]
    effective = digest_effective_pool(pool_all, _CFG)
    verdicts = [_v(a, "離題" if a["link"] == _u(4)[0] else "切題", f"原因{i}")
                for i, a in enumerate(effective)]
    selected, excluded = select_on_topic(effective, verdicts, 3)
    assert _links(selected) == _u(2, 3, 1)
    assert [e["article"]["link"] for e in excluded] == _u(4)


def test_off_topic_after_the_cut_still_excluded():
    """排除清單列出每一篇離題（FR-004 每篇一行），排在第 max_articles 名之後的也算。"""
    eff = _effective(5)
    verdicts = [
        _v(eff[0], "切題", "甲"), _v(eff[1], "切題", "乙"), _v(eff[2], "切題", "丙"),
        _v(eff[3], "離題", "丁"), _v(eff[4], "離題", "戊"),
    ]
    selected, excluded = select_on_topic(eff, verdicts, 2)
    assert _links(selected) == _u(1, 2)
    assert [(e["article"]["link"], e["reason"]) for e in excluded] == [(_u(4)[0], "丁"), (_u(5)[0], "戊")]


# ── 不拿離題稿補滿（Edge Cases）─────────────────────────────────────────────

def test_fewer_on_topic_than_max_selects_only_on_topic():
    eff = _effective(5)
    kinds = ["離題", "離題", "切題", "離題", "切題"]
    verdicts = [_v(a, k, f"原因{i}") for i, (a, k) in enumerate(zip(eff, kinds))]
    selected, excluded = select_on_topic(eff, verdicts, 3)
    assert _links(selected) == _u(3, 5)
    assert [e["article"]["link"] for e in excluded] == _u(1, 2, 4)


def test_no_on_topic_selects_nothing():
    eff = _effective(3)
    verdicts = [_v(a, "離題", f"原因{i}") for i, a in enumerate(eff)]
    selected, excluded = select_on_topic(eff, verdicts, 3)
    assert selected == []
    assert [e["reason"] for e in excluded] == ["原因0", "原因1", "原因2"]


def test_empty_pool_selects_nothing():
    assert select_on_topic([], [], 3) == ([], [])


# ── 只依標題的判定帶標示（FR-005）：排除清單帶得出 log 行要印的欄位 ──────────

def test_excluded_carries_title_only_flag_and_log_fields():
    """log 行印標題、來源、原因，只依標題的在行尾標明（contracts/relevance-judge.md）。"""
    eff = _effective(5)
    verdicts = [
        _v(eff[0], "離題", "看不出跟交通有關", title_only=True),
        _v(eff[1], "切題", "交通部預告修法", title_only=True),
        _v(eff[2], "離題", "產品新聞"),
        _v(eff[3], "離題", "選戰花絮", title_only=True),
        _v(eff[4], "切題", "單一事故報導"),
    ]
    _, excluded = select_on_topic(eff, verdicts, 3)
    rows = [(e["article"]["title"], e["article"]["source"], e["reason"], e["title_only"]) for e in excluded]
    assert rows == [
        ("文章1", "來源1", "看不出跟交通有關", True),
        ("文章3", "來源3", "產品新聞", False),
        ("文章4", "來源4", "選戰花絮", True),
    ]


# ── 觸發篇數不變（FR-013）：判定只作用在選材，不改輸入 ───────────────────────

@pytest.mark.parametrize("kinds", [
    ["切題"] * 5,
    ["離題"] * 5,
    ["離題", "切題", "離題", "切題", "離題"],
])
def test_trigger_count_and_inputs_unchanged_whatever_the_verdicts(kinds):
    arts = [_art(i, q) for i, q in enumerate([0.21, 0.50, 0.05, 0.37, 0.18, 0.44], 1)]
    _, pool_all, eff_count = select_digest_pool(arts, "道安政策", _CFG, set())
    effective = digest_effective_pool(pool_all, _CFG)
    verdicts = [_v(a, k, f"原因{i}") for i, (a, k) in enumerate(zip(effective, kinds))]
    before = copy.deepcopy((arts, pool_all, effective, verdicts))
    result = select_on_topic(effective, verdicts, 3)
    assert len(result) == 2
    assert (arts, pool_all, effective, verdicts) == before
    assert select_digest_pool(arts, "道安政策", _CFG, set())[2] == eff_count == len(effective) == 5


# ── 配對：verdicts[i] 對應 effective[i]，對不上就丟 ValueError，不靜默選材 ──────

def test_verdicts_one_short_raises():
    eff = _effective(3)
    verdicts = [_v(a, "切題", f"原因{i}") for i, a in enumerate(eff[:2])]
    with pytest.raises(ValueError) as ei:
        select_on_topic(eff, verdicts, 3)
    assert "[2]" in str(ei.value) and _u(3)[0] in str(ei.value)


def test_verdicts_one_long_raises():
    eff = _effective(3)
    verdicts = [_v(a, "切題", f"原因{i}") for i, a in enumerate(eff + [_art(9, 0.10)])]
    with pytest.raises(ValueError) as ei:
        select_on_topic(eff, verdicts, 3)
    assert "[3]" in str(ei.value) and _u(9)[0] in str(ei.value)


def test_missing_verdict_names_first_misaligned_index():
    """第 3 名的判定漏了：從 [2] 起全部錯位，訊息指第一個錯位，不是最後的篇數差。"""
    eff = _effective(5)
    verdicts = [_v(eff[i], "切題", f"原因{i}") for i in (0, 1, 3, 4)]
    with pytest.raises(ValueError) as ei:
        select_on_topic(eff, verdicts, 3)
    msg = str(ei.value)
    assert "[2]" in msg and _u(3)[0] in msg and _u(4)[0] in msg
    assert "[3]" not in msg and "[4]" not in msg


def test_swapped_verdicts_raise_at_first_swap():
    eff = _effective(4)
    verdicts = [_v(eff[i], "切題", f"原因{i}") for i in (0, 2, 1, 3)]
    with pytest.raises(ValueError) as ei:
        select_on_topic(eff, verdicts, 4)
    assert "[1]" in str(ei.value) and "[2]" not in str(ei.value)


def test_link_mismatch_at_last_index_after_the_cut_raises():
    eff = _effective(5)
    verdicts = [_v(a, "切題", f"原因{i}") for i, a in enumerate(eff)]
    verdicts[4] = _v(_art(8, 0.20), "離題", "別篇")
    with pytest.raises(ValueError) as ei:
        select_on_topic(eff, verdicts, 2)
    assert "[4]" in str(ei.value) and _u(8)[0] in str(ei.value)


@pytest.mark.parametrize("bad", ["無法判", "", None])
def test_unknown_verdict_raises(bad):
    eff = _effective(4)
    verdicts = [_v(a, "切題", f"原因{i}") for i, a in enumerate(eff)]
    verdicts[3] = _v(eff[3], bad, "原因3")
    with pytest.raises(ValueError) as ei:
        select_on_topic(eff, verdicts, 2)
    assert "[3]" in str(ei.value) and _u(4)[0] in str(ei.value)


# ── select_included（T024，FR-013、FR-014）：只選判收的，不補滿 ─────────────────────

def _j(article, verdict, reason="原因", basis="標題"):
    return {"link": article["link"], "verdict": verdict, "reason": reason, "basis": basis}


def test_only_included_are_selected_up_to_max_and_the_count_covers_the_rest():
    """收在第 1、4、5、6 名、max 3：選 1、4、5；第 6 名判收沒選進，不算排除。有疑慮當收會多出第 3 名。"""
    eff = _effective(6)
    verdicts = [_j(a, v) for a, v in zip(eff, ["收", "不收", "有疑慮", "收", "收", "收"])]
    selected, excluded, included_count = select_included(eff, verdicts, 3)
    assert _links(selected) == _u(1, 4, 5)
    assert [e["article"]["link"] for e in excluded] == _u(2, 3)
    assert included_count == 4


def test_fewer_included_than_max_is_not_topped_up():
    eff = _effective(5)
    verdicts = [_j(a, v) for a, v in zip(eff, ["不收", "有疑慮", "收", "不收", "收"])]
    selected, excluded, included_count = select_included(eff, verdicts, 4)
    assert (_links(selected), len(excluded), included_count) == (_u(3, 5), 3, 2)


def test_excluded_carries_verdict_reason_and_basis_even_after_the_cut():
    eff = _effective(5)
    verdicts = [_j(eff[0], "收"), _j(eff[1], "收"), _j(eff[2], "不收", "只說成果", "內文"),
                _j(eff[3], "有疑慮", "看不出論點", "只有標題"), _j(eff[4], "不收", "主體不是交通", "簡介")]
    selected, excluded, included_count = select_included(eff, verdicts, 1)
    assert (_links(selected), included_count) == (_u(1), 2)
    assert excluded == [
        {"article": eff[2], "verdict": "不收", "reason": "只說成果", "basis": "內文"},
        {"article": eff[3], "verdict": "有疑慮", "reason": "看不出論點", "basis": "只有標題"},
        {"article": eff[4], "verdict": "不收", "reason": "主體不是交通", "basis": "簡介"},
    ]


@pytest.mark.parametrize("verdict", VERDICTS)
def test_every_contract_verdict_is_handled_and_only_one_selects(verdict):
    eff = _effective(2)
    selected, excluded, included_count = select_included(eff, [_j(a, verdict) for a in eff], 5)
    expected = ([1, 2], 0, 2) if verdict == "收" else ([], 2, 0)
    assert (_links(selected), len(excluded), included_count) == (_u(*expected[0]), *expected[1:])


def test_empty_pool_includes_nothing():
    assert select_included([], [], 3) == ([], [], 0)


@pytest.mark.parametrize("kind", VERDICTS)
def test_inclusion_changes_neither_the_trigger_count_nor_its_inputs(kind):
    arts = [_art(i, q) for i, q in enumerate([0.21, 0.50, 0.05, 0.37, 0.18, 0.44], 1)]
    _, pool_all, eff_count = select_digest_pool(arts, "道安政策", _CFG, set())
    effective = digest_effective_pool(pool_all, _CFG)
    verdicts = [_j(a, kind) for a in effective]
    before = copy.deepcopy((arts, pool_all, effective, verdicts))
    select_included(effective, verdicts, 3)
    assert (arts, pool_all, effective, verdicts) == before
    assert select_digest_pool(arts, "道安政策", _CFG, set())[2] == eff_count == 5


@pytest.mark.parametrize("change, message", [
    (lambda v: v.pop(), "收錄判定比有效池少：effective[3]（https://example.com/4）沒有判定"),
    (lambda v: v.pop(1), "收錄判定對不上有效池：effective[1] 是 https://example.com/2，verdicts[1] 是 https://example.com/3"),
    (lambda v: v.append(_j(_art(9, 0.1), "收")), "收錄判定比有效池多：verdicts[4]（https://example.com/9）沒有對應的文章"),
    (lambda v: v.reverse(), "收錄判定對不上有效池：effective[0] 是 https://example.com/1，verdicts[0] 是 https://example.com/4"),
    (lambda v: v[3].update(link="https://example.com/8"),
     "收錄判定對不上有效池：effective[3] 是 https://example.com/4，verdicts[3] 是 https://example.com/8"),
    (lambda v: v[3].update(verdict="切題"), "判定值不是收、不收或有疑慮：verdicts[3]（https://example.com/4）是 '切題'"),
    (lambda v: v[3].update(verdict=None), "判定值不是收、不收或有疑慮：verdicts[3]（https://example.com/4）是 None"),
], ids=["one-short", "one-missing", "one-long", "reversed", "last-link", "old-verdict", "none"])
def test_verdicts_that_do_not_match_the_pool_raise(change, message):
    """對不上的在第 max_articles 名之後也丟，訊息指第一個出問題的。"""
    eff = _effective(4)
    verdicts = [_j(a, "收") for a in eff]
    change(verdicts)
    with pytest.raises(ValueError) as ei:
        select_included(eff, verdicts, 2)
    assert str(ei.value) == message
