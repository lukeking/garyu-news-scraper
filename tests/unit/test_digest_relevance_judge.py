"""spec 022 相關性判斷（T006）：輸入怎麼編、prompt 帶什麼、回應怎麼解析，契約照 contracts/relevance-judge.md。
判準文字從 spec.md、裁定集從 relevance-rulings.jsonl 讀，不手抄；Gemini 一律換成假的 requests.post，不碰網路。"""
import json
import logging
import os
import re
import sys
from types import SimpleNamespace

import pytest
import requests

_REPO = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, _REPO)

from src import analyzer  # noqa: E402

SPEC_DIR = os.path.join(_REPO, "specs", "022-policy-digest-relevance")
FAKE_KEY = "fake-not-a-real-key"
BASE = "gemini-3.8-flash"
LINE_PREFIX = "相關性判斷的模型設定："
LABEL = "測試用類別標籤"


def _article(title, summary, link, score=1.0):
    return {"title": title, "summary": summary, "link": link, "source": "某某新聞網",
            "published": "2026-12-08T01:00:00+00:00", "initial_quality_score": score}


A = _article("交通部公告高齡駕駛換照新制",
             "交通部公告高齡駕駛換照新制，明年起七十五歲以上的駕駛人換照時須通過認知功能測驗。",
             "https://example.com/a", 1.5)
B = _article("台中市科技執法上路 - 某報", "台中市科技執法上路 獨家短訊", "https://example.com/b", 2.5)
C = _article("立委質詢交通部長選區道路",
             "立法委員在質詢時要求交通部盤點選區內的道路改善工程，部長表示會再研議後回覆。",
             "https://example.com/c", 3.5)
POOL = [A, B, C]


def test_fixture_preconditions():
    assert [analyzer._is_title_only_article(a) for a in POOL] == [False, True, False]
    assert "獨家短訊" not in B["title"]


# ── 輸入 ──────────────────────────────────────────────────────────────────────

def test_input_numbers_1_to_n_in_the_given_order_without_sorting():
    out = analyzer.build_relevance_input(POOL)
    heads = [out.find(f"[{i}] 標題：{a['title']}") for i, a in enumerate(POOL, 1)]
    assert heads[0] == 0 and heads[0] < heads[1] < heads[2], "照傳入順序編號；分數是遞增的，照分數排就會反過來"
    assert "[4]" not in out
    assert f"[1] 標題：{A['title']}\n    摘要：{A['summary']}" in out
    assert f"[3] 標題：{C['title']}\n    摘要：{C['summary']}" in out


def test_title_only_article_shows_the_mark_and_none_of_its_summary():
    out = analyzer.build_relevance_input(POOL)
    assert f"[2] 標題：{B['title']}\n    摘要：（僅標題）" in out
    assert "獨家短訊" not in out
    assert out.count("（僅標題）") == 1


def test_input_carries_no_link_source_date_or_score():
    out = analyzer.build_relevance_input(POOL)
    for a in POOL:
        assert a["link"] not in out
        assert str(a["initial_quality_score"]) not in out
    assert "某某新聞網" not in out
    assert "2026-12-08" not in out


def test_summary_is_cut_at_400_chars(monkeypatch):
    monkeypatch.setattr(analyzer, "DIGEST_SUMMARY_CHARS", 10)
    a401 = _article("四百零一字的摘要", "甲" * 400 + "乙", "https://example.com/d")
    a400 = _article("剛好四百字的摘要", "丙" * 399 + "丁", "https://example.com/e")
    out = analyzer.build_relevance_input([a401, a400])
    assert out.count("甲") == 400 and "乙" not in out
    assert "丙" * 399 + "丁" in out


def test_empty_pool_builds_empty_input():
    assert analyzer.build_relevance_input([]) == ""


# ── prompt ────────────────────────────────────────────────────────────────────

def _fr003_criteria():
    text = open(os.path.join(SPEC_DIR, "spec.md"), encoding="utf-8").read()
    out = {}
    for kind in ("切題", "離題"):
        found = re.findall(rf"^\s+- {kind}：(.+)$", text, re.M)
        assert len(found) == 1, f"spec.md 應該剛好有一行「- {kind}：」"
        out[kind] = re.sub(r"，已定 \d{4}-\d{2}-\d{2}", "", found[0]).strip()
    return out


def _rulings():
    path = os.path.join(SPEC_DIR, "relevance-rulings.jsonl")
    rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    assert rows and all(r["title"] and r["link"] for r in rows)
    return rows


def _ruling_hits(text):
    hits = []
    for r in _rulings():
        for probe in (r["title"], r["title"].rsplit(" - ", 1)[0], r["link"]):
            if probe in text:
                hits.append(probe)
    return hits


def test_prompt_carries_fr003_criteria_verbatim():
    criteria = _fr003_criteria()
    for kind, text in criteria.items():
        assert len(text) > 100, f"{kind} 的判準沒有讀到"
        assert "已定" not in text
        assert text in analyzer.RELEVANCE_SYSTEM_PROMPT or text in analyzer.RELEVANCE_PROMPT_TEMPLATE, kind
    assert "已定" not in analyzer.RELEVANCE_SYSTEM_PROMPT + analyzer.RELEVANCE_PROMPT_TEMPLATE


def test_prompt_states_title_only_rule_two_verdicts_and_json_only():
    prompt = analyzer.RELEVANCE_SYSTEM_PROMPT + analyzer.RELEVANCE_PROMPT_TEMPLATE
    assert "「（僅標題）」" in prompt and "只依標題判" in prompt
    assert "判定只能是「切題」或「離題」" in prompt and "不得寫「無法判斷」" in prompt
    assert "只回覆一個 JSON 陣列" in prompt
    assert "每個編號都要判，而且只判一次" in prompt
    assert "從標題看不出跟交通有關就判離題" in prompt


def test_prompt_json_example_round_trips_through_the_parser():
    example = analyzer.RELEVANCE_SYSTEM_PROMPT.rsplit("格式如下：\n", 1)[1]
    verdicts, reason = analyzer.parse_relevance_response(example, 2)
    assert reason == ""
    assert [(v["id"], v["verdict"]) for v in verdicts] == [(1, "切題"), (2, "離題")]


def test_ruling_probe_bites():
    rows = _rulings()
    assert len(_ruling_hits("前文" + rows[0]["title"] + "後文" + rows[-1]["link"])) >= 2
    assert _ruling_hits(rows[1]["title"].rsplit(" - ", 1)[0]) != []


def test_prompt_carries_no_ruling_set_article():
    assert _ruling_hits(analyzer.RELEVANCE_SYSTEM_PROMPT) == []
    assert _ruling_hits(analyzer.RELEVANCE_PROMPT_TEMPLATE) == []


# ── 回應解析 ──────────────────────────────────────────────────────────────────

def _item(i, verdict="切題", reason="原因"):
    return {"id": i, "verdict": verdict, "reason": reason}


def _resp(*items):
    return json.dumps(list(items), ensure_ascii=False)


VALID = _resp(_item(3, "離題", "原因三"), _item(1, "切題", "原因一"), _item(2, "離題", "原因二"))
PARSED = [{"id": 1, "verdict": "切題", "reason": "原因一"},
          {"id": 2, "verdict": "離題", "reason": "原因二"},
          {"id": 3, "verdict": "離題", "reason": "原因三"}]


@pytest.mark.parametrize("text", [
    VALID,
    "```json\n" + VALID + "\n```",
    "```json\n" + json.dumps(json.loads(VALID), ensure_ascii=False, indent=2) + "\n```",
    "以下是判斷結果：\n" + VALID,
    VALID + "\n以上共三篇。",
], ids=["bare", "fenced", "fenced-indented", "leading-text", "trailing-text"])
def test_valid_response_is_sorted_by_id(text):
    assert analyzer.parse_relevance_response(text, 3) == (PARSED, "")


def test_valid_reason_is_stripped():
    text = _resp(_item(1, "切題", "  原因一\n"))
    assert analyzer.parse_relevance_response(text, 1) == ([{"id": 1, "verdict": "切題", "reason": "原因一"}], "")


def test_valid_reason_is_one_line_for_the_exclusion_log():
    text = _resp(_item(1, "切題", "原因\n一\r二\u2028三\t四"))
    assert analyzer.parse_relevance_response(text, 1) == ([{"id": 1, "verdict": "切題", "reason": "原因 一 二 三 四"}], "")


def test_deeply_nested_reply_is_not_json_instead_of_raising():
    assert analyzer.parse_relevance_response("[" * 100000 + "]" * 100000, 3) == (None, "回應不是 JSON")


@pytest.mark.parametrize("items, reason", [
    ((_item(1), _item(2)), "缺號：3"),
    ((_item(2),), "缺號：1、3"),
    ((_item(1), _item(1), _item(2), _item(3)), "重號：1"),
    ((_item(1), _item(2), _item(2), _item(3)), "重號：2"),
    ((_item(1), _item(2), _item(3), _item(3)), "重號：3"),
    ((_item(1), _item(2), _item(3), _item(4)), "多出的號：4"),
    ((_item(0), _item(1), _item(2), _item(3)), "多出的號：0"),
    ((_item(1), _item(2), _item(3), _item(7), _item(7)), "多出的號：7"),
    ((_item(0), _item(1), _item(2)), "缺號：3，多出的號：0"),
    ((_item(1), _item(2, "無法判斷"), _item(3)), '判定值不合：id 2 是 "無法判斷"'),
    ((_item(1), _item(2, " 切題"), _item(3)), '判定值不合：id 2 是 " 切題"'),
    ((_item(1), _item(2, "切題\n離題"), _item(3)), '判定值不合：id 2 是 "切題\\n離題"'),
    ((_item(1), _item(2, ["切題"]), _item(3)), '判定值不合：id 2 是 ["切題"]'),
    ((_item(1), _item(2, "乙" * 28), _item(3)), '判定值不合：id 2 是 "' + "乙" * 28 + '"'),
    ((_item(1), _item(2, "乙" * 29), _item(3)), '判定值不合：id 2 是 "' + "乙" * 29 + "…"),
    ((_item(1), _item(2, "甲" * 300), _item(3)), '判定值不合：id 2 是 "' + "甲" * 29 + "…"),
    ((_item(1), _item(2, "切題", ""), _item(3)), "原因是空的：id 2"),
    ((_item(1), _item(2, "切題", "  \n "), _item(3)), "原因是空的：id 2"),
    ((_item(1), _item(2, "切題", None), _item(3)), "原因不是文字：id 2"),
    (({"id": True, "verdict": "切題", "reason": "r"}, _item(2), _item(3)), "編號不是整數：第 1 項的 id 是 true"),
    ((_item(1), {"id": "2", "verdict": "切題", "reason": "r"}, _item(3)), '編號不是整數：第 2 項的 id 是 "2"'),
    ((_item(1), {"id": "第\n" + "二" * 99, "verdict": "切題", "reason": "r"}, _item(3)),
     '編號不是整數：第 2 項的 id 是 "第\\n' + "二" * 26 + "…"),
    ((_item(1), {"id": 2, "reason": "r"}, _item(3)), "回應項目缺欄位：第 2 項缺 verdict"),
    ((_item(1), {"verdict": "切題"}, _item(3)), "回應項目缺欄位：第 2 項缺 id、reason"),
], ids=["missing-3", "missing-1-3", "dup-1", "dup-2", "dup-3", "extra-4", "extra-0", "extra-7-twice",
        "missing-and-extra", "verdict-cannot-tell", "verdict-padded", "verdict-newline", "verdict-list",
        "verdict-30-chars", "verdict-31-chars", "verdict-300-chars", "reason-empty", "reason-blank",
        "reason-null", "id-true", "id-string", "id-long-string", "item-missing-verdict", "item-missing-id-reason"])
def test_contract_violation_returns_none_and_its_reason(items, reason):
    result = analyzer.parse_relevance_response(_resp(*items), 3)
    assert result == (None, reason)
    assert "\n" not in result[1], "原因要放進 Unit 7 的一行 log"


@pytest.mark.parametrize("text, reason", [
    ("抱歉，這批報導我無法判斷。", "回應不是 JSON"),
    ("", "回應不是 JSON"),
    ('[{"id": 1, "verdict": "切題", "reason": "r"},]', "回應不是 JSON"),
    ('[{"id": 1, "verdict": "切題", "reason": "r"}', "回應不是 JSON"),
    ('{"id": 1, "verdict": "切題", "reason": "r"}', "回應不是 JSON 陣列"),
    ('"切題"', "回應不是 JSON 陣列"),
    ("[1, 2, 3]", "回應項目不是物件：第 1 項"),
], ids=["prose", "empty", "trailing-comma", "truncated", "object", "string", "items-not-objects"])
def test_unparseable_response_returns_none_and_its_reason(text, reason):
    assert analyzer.parse_relevance_response(text, 3) == (None, reason)


# ── 判斷呼叫 ──────────────────────────────────────────────────────────────────

class _Resp:
    headers = {}
    text = ""

    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body


def _ok(text):
    return _Resp(200, {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]})


@pytest.fixture
def gem(monkeypatch, caplog):
    """假的 requests.post：replies 依序取用（回應或要丟的例外），sent 記下每次送出的模型、payload、timeout。"""
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    monkeypatch.setenv("GEMINI_MAX_RETRIES", "1")
    monkeypatch.setattr(analyzer, "GEMINI_MODEL", BASE)
    monkeypatch.setattr(analyzer.time, "sleep", lambda _s: None)
    for name in ("GEMINI_MODEL_RELEVANCE", "GEMINI_MAX_OUTPUT_TOKENS"):
        monkeypatch.delenv(name, raising=False)
    caplog.set_level(logging.INFO)
    g = SimpleNamespace(sent=[], replies=[])

    def fake_post(url, json=None, timeout=None, headers=None, **kwargs):
        g.sent.append({"model": url.rsplit("/", 1)[-1].split(":")[0], "json": json, "timeout": timeout})
        item = g.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(analyzer.requests, "post", fake_post)
    g.lines = lambda: [r.getMessage() for r in caplog.records if r.getMessage().startswith(LINE_PREFIX)]
    return g


def _texts(sent):
    p = sent["json"]
    return p["system_instruction"]["parts"][0]["text"], p["contents"][0]["parts"][0]["text"]


def test_valid_response_maps_by_id_to_pool_order(gem):
    gem.replies.append(_ok(VALID))
    before = analyzer.get_call_counts()["generative"]
    judgements, reason = analyzer.judge_digest_relevance(POOL, LABEL)
    assert reason == ""
    assert judgements == [
        {"link": "https://example.com/a", "verdict": "切題", "reason": "原因一", "title_only": False},
        {"link": "https://example.com/b", "verdict": "離題", "reason": "原因二", "title_only": True},
        {"link": "https://example.com/c", "verdict": "離題", "reason": "原因三", "title_only": False},
    ]
    assert len(gem.sent) == 1
    assert analyzer.get_call_counts()["generative"] - before == 1


def test_request_carries_the_prompt_and_no_new_knob(gem):
    gem.replies.append(_ok(VALID))
    analyzer.judge_digest_relevance(POOL, LABEL)
    system, user = _texts(gem.sent[0])
    assert system == analyzer.RELEVANCE_SYSTEM_PROMPT
    assert f"「{LABEL}」" in user.splitlines()[0]
    assert "共 3 篇，編號 [1] 到 [3]" in user
    assert analyzer.build_relevance_input(POOL) in user
    for text in _fr003_criteria().values():
        assert text in system + user
    for a in POOL:
        assert a["link"] not in system + user
    assert gem.sent[0]["timeout"] == 120
    assert gem.sent[0]["json"]["generationConfig"]["maxOutputTokens"] == 8192


@pytest.mark.parametrize("own, sent_model, line", [
    ("gemini-3.8-pro", "gemini-3.8-pro", "相關性判斷的模型設定：模型尾段=pro（來源：GEMINI_MODEL_RELEVANCE）"),
    ("  gemini-3.8-lite\n", "gemini-3.8-lite", "相關性判斷的模型設定：模型尾段=lite（來源：GEMINI_MODEL_RELEVANCE）"),
    (None, BASE, "相關性判斷的模型設定：模型尾段=flash（來源：GEMINI_MODEL_NAME）"),
    ("", BASE, "相關性判斷的模型設定：模型尾段=flash（來源：GEMINI_MODEL_NAME）"),
    ("   ", BASE, "相關性判斷的模型設定：模型尾段=flash（來源：GEMINI_MODEL_NAME）"),
], ids=["own", "own-padded", "unset", "empty", "blank"])
def test_model_variable_and_its_line(gem, monkeypatch, own, sent_model, line):
    if own is not None:
        monkeypatch.setenv("GEMINI_MODEL_RELEVANCE", own)
    gem.replies.append(_ok(VALID))
    analyzer.judge_digest_relevance(POOL, LABEL)
    assert [s["model"] for s in gem.sent] == [sent_model]
    assert gem.lines() == [line]


def test_model_line_once_while_call_gemini_retries(gem, monkeypatch):
    monkeypatch.setenv("GEMINI_MAX_RETRIES", "2")
    gem.replies += [_Resp(503, {}), _ok(VALID)]
    before = analyzer.get_call_counts()["generative"]
    judgements, reason = analyzer.judge_digest_relevance(POOL, LABEL)
    assert (len(judgements), reason) == (3, "")
    assert len(gem.sent) == 2 and analyzer.get_call_counts()["generative"] - before == 2
    assert gem.lines() == ["相關性判斷的模型設定：模型尾段=flash（來源：GEMINI_MODEL_NAME）"]


@pytest.mark.parametrize("reply", [_Resp(500, {}), requests.ConnectionError("連不上")], ids=["http-500", "connection"])
def test_failed_call_returns_none_and_call_failed(gem, reply):
    gem.replies.append(reply)
    assert analyzer.judge_digest_relevance(POOL, LABEL) == (None, "呼叫失敗")
    assert len(gem.sent) == 1
    assert gem.lines() == ["相關性判斷的模型設定：模型尾段=flash（來源：GEMINI_MODEL_NAME）"]


def test_200_without_candidates_is_owned_by_the_judge(gem):
    gem.replies.append(_Resp(200, {}))
    result, reason = analyzer.judge_digest_relevance(POOL, LABEL)
    assert result is None and reason.startswith("呼叫失敗")
    assert reason == "呼叫失敗：KeyError"


@pytest.mark.parametrize("text, reason", [
    (_resp(_item(1), _item(2)), "缺號：3"),
    ("抱歉，我無法判斷。", "回應不是 JSON"),
    (_resp(_item(1), _item(2, "無法判斷"), _item(3)), '判定值不合：id 2 是 "無法判斷"'),
], ids=["missing", "prose", "verdict"])
def test_contract_violating_response_returns_none_and_its_reason(gem, text, reason):
    gem.replies.append(_ok(text))
    assert analyzer.judge_digest_relevance(POOL, LABEL) == (None, reason)


def test_empty_pool_sends_nothing(gem):
    before = analyzer.get_call_counts()["generative"]
    assert analyzer.judge_digest_relevance([], LABEL) == ([], "")
    assert gem.sent == [] and analyzer.get_call_counts()["generative"] == before
    assert gem.lines() == []


def test_missing_api_key_raises_and_sends_nothing(gem, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(RuntimeError):
        analyzer.judge_digest_relevance(POOL, LABEL)
    assert gem.sent == []
