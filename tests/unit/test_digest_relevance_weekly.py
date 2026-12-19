"""spec 022 Unit 7：週交通分析腳本接上政策彙整的相關性判斷（T012）。跑真的 main()，只換資料庫的 client 與讀取、
Gemini 的 HTTP、設定與站台根目錄；判斷的回應由假的 HTTP 依 prompt 裡的標題回。log 行照 contracts/relevance-judge.md 用字面值寫。"""
import copy
import importlib.util
import json
import logging
import os
import re
import sys
from types import SimpleNamespace
from unittest.mock import patch

import dotenv
import pytest
import yaml

_ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, _ROOT)

from src import analyzer, publisher, storage  # noqa: E402
from src.pipeline_config import load_pipeline_config, reset_caches  # noqa: E402

_SPEC = importlib.util.spec_from_file_location(
    "weekly_relevance_under_test", os.path.join(_ROOT, "scripts", "traffic_weekly_analysis.py"))
weekly = importlib.util.module_from_spec(_SPEC)
# 模組層會 load_dotenv() 與 logging.basicConfig()：擋掉，免得真的憑證進到 pytest 行程、全域 log 等級被改
with patch.object(dotenv, "load_dotenv", lambda *a, **k: False), \
        patch.object(logging, "basicConfig", lambda *a, **k: None):
    _SPEC.loader.exec_module(weekly)

POLICY = {"trigger_count": 5, "quality_floor": 0.18, "max_articles": 4, "relevance": True}
WALK = {"trigger_count": 2, "quality_floor": 0.18, "max_articles": 2, "relevance": False}
CONFIG = {
    "jaccard": {"merge_threshold": 0.45, "cluster_lower": 0.20},
    "topic_scoring": {"min_threshold": 1.5, "max_hot_topics": 3, "novelty_growth_pct": 0.5},
    "topic_identity": {"similarity_threshold": 0.3},
    "buffer": {"max_age_weeks": 8},
    "category_digest": {"道安政策": POLICY},
}


def tokens(title):
    if title.startswith("m1_"):
        return frozenset({"m1", title})
    return frozenset({f"{title}x", f"{title}y"})


def _art(key, title, cat, q, source, published, summary):
    return {"link": f"https://{key}", "title": title, "major_category": cat, "initial_quality_score": q,
            "source": source, "published": published, "summary": summary}


def _policy(key, title, q, source, published, summary):
    return _art(f"p/{key}", title, "道安政策", q, source, published, summary)


M1A = _art("m/1a", "m1_a", "機車事故", 0.7, "車a", "2026-12-10T00:00:00+00:00", "機車行經路口與轎車碰撞，騎士送醫治療中。")
M1B = _art("m/1b", "m1_b", "機車事故", 0.9, "車b", "2026-12-11T00:00:00+00:00", "")
HIGH = _policy("high", "交通部公告高齡駕駛換照新制", 0.90, "交通部", "2026-12-14T02:00:00+00:00",
               "交通部今天公告七十五歲以上駕駛人換照新制，明年三月起須通過認知測驗才能換發駕照。")
ELECTION = _policy("election", "市長候選人提出捷運延伸政見", 0.85, "選舉新聞網", "2026-12-12T00:00:00+00:00",
                   "市長候選人今天發表交通政見，主打捷運延伸與公車免費，並批評對手的市政規劃。")
CHARITY = _policy("charity", "基金會年終感恩餐會", 0.80, "公益日報", "2026-12-14T05:00:00+00:00", "")
CAMERA = _policy("camera", "台中三處路口啟用科技執法", 0.75, "台中市政府", "2026-12-10T03:00:00+00:00",
                 "台中市警察局下月起在三處路口啟用科技執法設備，取締闖紅燈與未禮讓行人。")
HELMET = _policy("helmet", "機車安全帽新規上路", 0.70, "地方新聞", "2026-12-11T03:00:00+00:00", "")
BUS = _policy("bus", "新北公車路線調整", 0.65, "新北市交通局", "2026-12-15T00:00:00+00:00",
              "新北市交通局公告下週一起調整十條公車路線，部分站位遷移，請乘客留意站牌公告。")
PARKING = _policy("parking", "路邊停車費率調漲", 0.60, "停車新聞", "2026-12-13T00:00:00+00:00",
                  "高雄市明年起調整路邊停車費率，市中心每小時調漲十元，假日另計。")
PRINT = _policy("print", "友善列印", 0.10, "友善列印頁", "2026-12-13T10:00:00+00:00", "列印本頁的內容請自行留存，謝謝您的閱讀與支持。")
WALK1 = _art("w/1", "斑馬線新標線試辦", "行人事故", 0.50, "行人日報", "2026-12-12T01:00:00+00:00",
             "台北市在十個路口試辦新式斑馬線標線，加寬行穿線並增設行人倒數燈號。")
WALK2 = _art("w/2", "路口行人庇護島完工", "行人事故", 0.45, "城市週報", "2026-12-12T02:00:00+00:00",
             "桃園市完成五處大型路口的行人庇護島工程，讓行人分段穿越更安全。")
WALK3 = _art("w/3", "學童通學步道改善", "行人事故", 0.40, "教育新聞", "2026-12-12T03:00:00+00:00",
             "新竹縣今年改善十二所國小周邊的通學步道，拓寬人行道並移除障礙物。")
# get_traffic_buffer 的順序（published 新到舊），跟分數的順序不同；PRINT 低於品質下限：在池裡、不進有效池
BUFFER = [BUS, CHARITY, HIGH, PRINT, PARKING, ELECTION, M1B, HELMET, M1A, CAMERA]
VERDICTS = {
    HIGH["title"]: ("切題", "交通部公告換照新制"),
    ELECTION["title"]: ("離題", "選戰新聞，交通只是政見之一"),
    CHARITY["title"]: ("離題", "標題看不出跟交通有關"),
    CAMERA["title"]: ("切題", "新設執法點寫了地點與取締項目"),
    HELMET["title"]: ("切題", "標題寫交通法規上路"),
    BUS["title"]: ("切題", "大眾運輸路線調整"),
    PARKING["title"]: ("切題", "公共停車收費"),
}

TRIGGER = "digest[道安政策] pool=8 effective=7 threshold=5 → TRIGGER"
JUDGE_HEAD = "以下是「道安政策」彙整的候選報導，共 7 篇，編號 [1] 到 [7]。"
SUMMARY = "digest[道安政策] 相關性：排除 2/7（只依標題 1）"
EXCLUDED = ["digest[道安政策] 排除：市長候選人提出捷運延伸政見｜選舉新聞網｜選戰新聞，交通只是政見之一",
            "digest[道安政策] 排除：基金會年終感恩餐會｜公益日報｜標題看不出跟交通有關（只依標題）"]
DIGESTING = "正在彙整：道安政策 · 彙整（選材 4 篇／池 8 篇）"
ON_TOPIC_TITLES = ["交通部公告高齡駕駛換照新制", "台中三處路口啟用科技執法", "新北公車路線調整"]
CURRENT_TITLES = ["交通部公告高齡駕駛換照新制", "市長候選人提出捷運延伸政見", "台中三處路口啟用科技執法"]
HOT_LINKS = ["https://m/1b", "https://m/1a"]
ON_TOPIC_WRITES = [("hot_topic_reports", "upsert", None),
                   ("articles", "update", ["https://p/high", "https://p/camera", "https://p/bus", "https://p/helmet"]),
                   ("articles", "update", ["https://p/charity", "https://p/print", "https://p/parking", "https://p/election"])]
CURRENT_WRITES = [("hot_topic_reports", "upsert", None),
                  ("articles", "update", ["https://p/high", "https://p/election", "https://p/camera", "https://p/charity"]),
                  ("articles", "update", ["https://p/bus", "https://p/print", "https://p/parking", "https://p/helmet"])]
BEFORE_DIGEST = [("articles", "delete", None), ("hot_topic_reports", "upsert", None), ("articles", "update", HOT_LINKS)]
DONE = "=== 週交通熱點分析完成，共發布 2 個熱點 ==="
SLEEP = ("sleep", 2.5)

HOT_TEXT = "### 一、事件\n機車碰撞 [1][2]。\n### 二、分析\n路口設計。\n### 三、建議\n加強宣導。"
DIGEST_RAW = "### 本期概覽\n本週各項新制。\n### 分節彙整\n- 新制上路 [1][2]\n### 待追蹤\n- 後續"


class _Resp:
    status_code = 200
    headers: dict = {}
    text = ""

    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


class _Query:
    """PostgREST builder 的替身：鏈式呼叫照收，execute 時把整串記進 client.calls，回空。"""

    def __init__(self, client, table):
        self._client, self._table, self._ops = client, table, []

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self._ops.append((name, args))
            return self
        return call

    def execute(self):
        self._client.calls.append((self._table, self._ops))
        return SimpleNamespace(data=[])


class _Client:
    def __init__(self):
        self.calls = []

    def table(self, name):
        return _Query(self, name)


def _writes(client):
    """每次 execute 縮成 (表, 第一個動作, in_ 的 link 清單或 None)。"""
    return [(table, ops[0][0], next((args[1] for name, args in ops if name == "in_"), None))
            for table, ops in client.calls]


def _ok(text):
    return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]}


def _answer(prompt, table):
    """照判斷 prompt 裡的 [i] 標題回 table 的判定；不認得的標題直接 KeyError。"""
    items = re.findall(r"^\[(\d+)\] 標題：(.*)$", prompt, re.M)
    return json.dumps([{"id": int(i), "verdict": table[t][0], "reason": table[t][1]} for i, t in items], ensure_ascii=False)


def _end(gen, emb):
    return f"[不發布] 生成式 LLM 呼叫 {gen} 次，embedding 呼叫 {emb} 次"


def _judge_lines(msgs, cat="道安政策"):
    return [m for m in msgs if m.startswith(f"digest[{cat}] 相關性") or m.startswith(f"digest[{cat}] 排除")]


def _prompts(h, kind):
    return [p for k, p in h.calls if k == kind]


def _titles(prompt):
    return re.findall(r"^    標題：(.*)$", prompt, re.M)


@pytest.fixture
def h(monkeypatch, tmp_path, caplog):
    h = SimpleNamespace(client=_Client(), buffer=BUFFER, config=copy.deepcopy(CONFIG), verdicts=dict(VERDICTS),
                        calls=[], events=[], site=tmp_path / "site")
    for name in ("GARYU_RUN_MODE", "TRAFFIC_POOL_DIR", "ANALYSIS_OUTPUT_DIR", "GEMINI_MODEL_RELEVANCE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-test-key")
    monkeypatch.setattr(storage, "_get_client", lambda: h.client)
    monkeypatch.setattr(storage, "get_traffic_buffer", lambda max_age_weeks=8: copy.deepcopy(h.buffer))
    monkeypatch.setattr(storage, "get_recent_hot_topic_reports", lambda *a, **k: [])
    monkeypatch.setattr("src.pipeline_config.load_pipeline_config", lambda *a, **k: h.config)
    monkeypatch.setattr("src.pipeline_config.load_category_taxonomy",
                        lambda *a, **k: {"道安政策": [], "行人事故": [], "機車事故": []})
    monkeypatch.setattr("src.pipeline_config.load_relevance_rules", lambda *a, **k: {})
    monkeypatch.setattr("src.filter.normalise_title", tokens)

    kinds = {analyzer.HOT_TOPIC_SYSTEM_PROMPT: "hot", analyzer.DIGEST_SYSTEM_PROMPT: "digest",
             analyzer.RELEVANCE_SYSTEM_PROMPT: "judge"}
    h.judge_body = lambda prompt: _ok(_answer(prompt, h.verdicts))

    def fake_post(url, **kwargs):
        payload = kwargs["json"]
        kind = kinds[payload["system_instruction"]["parts"][0]["text"]]
        prompt = payload["contents"][0]["parts"][0]["text"]
        h.calls.append((kind, prompt))
        h.events.append(("post", kind))
        if kind == "judge":
            return _Resp(h.judge_body(prompt))
        return _Resp(_ok(HOT_TEXT if kind == "hot" else DIGEST_RAW))

    monkeypatch.setattr(analyzer.requests, "post", fake_post)
    # weekly.time 與 analyzer.time 是同一個 time 模組：每一次 sleep 都記進事件序列
    monkeypatch.setattr(weekly.time, "sleep", lambda s: h.events.append(("sleep", s)))

    monkeypatch.setattr(publisher, "ROOT_DIR", h.site)
    (h.site / "pages" / "traffic").mkdir(parents=True)
    (h.site / "pages" / "traffic" / "hot_topics.json").write_text('{"report_count": 0}', encoding="utf-8")

    def run(mode=None):
        if mode is None:
            monkeypatch.delenv("GARYU_RUN_MODE", raising=False)
        else:
            monkeypatch.setenv("GARYU_RUN_MODE", mode)
        h.client = _Client()
        h.calls.clear()
        h.events.clear()
        caplog.clear()
        with caplog.at_level(logging.INFO):
            try:
                weekly.main()
            finally:
                h.msgs = [r.getMessage() for r in caplog.records]
        return h.msgs

    h.run = run
    return h


# ── 判斷有執行：log 行、選材、消耗（FR-004、FR-005、FR-013）──────────────────────

def test_judge_excludes_off_topic_and_the_digest_is_generated_from_the_on_topic(h):
    msgs = h.run()
    (judge_prompt,) = _prompts(h, "judge")
    assert judge_prompt.splitlines()[0] == JUDGE_HEAD, "判的是有效池 7 篇，標籤是類別名"
    assert _judge_lines(msgs) == [SUMMARY, *EXCLUDED]
    assert msgs.index(TRIGGER) < msgs.index(SUMMARY) < msgs.index(EXCLUDED[0]) < msgs.index(EXCLUDED[1]) < msgs.index(DIGESTING)
    assert [_titles(p) for p in _prompts(h, "digest")] == [ON_TOPIC_TITLES], "切題的照分數補滿，離題的不進生成"
    assert _writes(h.client) == BEFORE_DIGEST + ON_TOPIC_WRITES, "被排除的照常消耗"
    assert "digest[道安政策] consumed=8" in msgs
    assert msgs[-1] == DONE


def test_summary_line_is_printed_when_nothing_is_excluded(h):
    h.verdicts = {t: ("切題", r) for t, (_, r) in VERDICTS.items()}
    msgs = h.run()
    assert _judge_lines(msgs) == ["digest[道安政策] 相關性：排除 0/7（只依標題 0）"]
    assert [_titles(p) for p in _prompts(h, "digest")] == [CURRENT_TITLES]
    assert _writes(h.client) == BEFORE_DIGEST + CURRENT_WRITES


def test_no_on_topic_left_skips_the_digest_without_consuming_and_says_why(h):
    h.verdicts = {t: ("離題", r) for t, (_, r) in VERDICTS.items()}
    msgs = h.run()
    assert _judge_lines(msgs) == [
        "digest[道安政策] 相關性：排除 7/7（只依標題 2）",
        "digest[道安政策] 排除：交通部公告高齡駕駛換照新制｜交通部｜交通部公告換照新制",
        "digest[道安政策] 排除：市長候選人提出捷運延伸政見｜選舉新聞網｜選戰新聞，交通只是政見之一",
        "digest[道安政策] 排除：基金會年終感恩餐會｜公益日報｜標題看不出跟交通有關（只依標題）",
        "digest[道安政策] 排除：台中三處路口啟用科技執法｜台中市政府｜新設執法點寫了地點與取締項目",
        "digest[道安政策] 排除：機車安全帽新規上路｜地方新聞｜標題寫交通法規上路（只依標題）",
        "digest[道安政策] 排除：新北公車路線調整｜新北市交通局｜大眾運輸路線調整",
        "digest[道安政策] 排除：路邊停車費率調漲｜停車新聞｜公共停車收費",
    ]
    last = msgs.index("digest[道安政策] 排除：路邊停車費率調漲｜停車新聞｜公共停車收費")
    assert msgs[last + 1] == "digest[道安政策] 不生成：排除之後沒有切題的文章（池不消耗）"
    assert _prompts(h, "digest") == []
    assert not [m for m in msgs if m.startswith("正在彙整") or "consumed=" in m]
    assert _writes(h.client) == BEFORE_DIGEST
    assert msgs[-1] == "=== 週交通熱點分析完成，共發布 1 個熱點 ==="


def test_on_topic_left_but_all_title_only_is_not_generated_and_not_consumed(h):
    h.verdicts = {t: ("切題" if t in (CHARITY["title"], HELMET["title"]) else "離題", r) for t, (_, r) in VERDICTS.items()}
    msgs = h.run()
    assert _judge_lines(msgs)[0] == "digest[道安政策] 相關性：排除 5/7（只依標題 0）"
    assert "正在彙整：道安政策 · 彙整（選材 2 篇／池 8 篇）" in msgs
    assert f"✗ 彙整 道安政策 · 彙整 全部只有標題（2 篇），不生成 ({weekly._week_start_date()})" in msgs
    assert "彙整 道安政策 · 彙整 分析結果為空，跳過（池不消耗）" in msgs
    assert _prompts(h, "digest") == []
    assert _writes(h.client) == BEFORE_DIGEST
    assert not [m for m in msgs if "consumed=" in m]


# ── 判斷沒有執行：退回現行選材（FR-006）────────────────────────────────────

@pytest.mark.parametrize("body, reason", [
    (_ok("抱歉，這批我沒辦法判斷。"), "回應不是 JSON"),
    (None, "缺號：7"),
    ({"candidates": [{"content": {"parts": []}, "finishReason": "SAFETY"}]}, "呼叫失敗"),
], ids=["not-json", "missing-id", "no-text"])
def test_judge_failure_falls_back_to_the_current_selection_and_says_why(h, body, reason):
    def missing_last(prompt):
        return _ok(json.dumps(json.loads(_answer(prompt, h.verdicts))[:-1], ensure_ascii=False))

    h.judge_body = (lambda prompt: body) if body is not None else missing_last
    msgs = h.run()
    assert len(_prompts(h, "judge")) == 1
    assert h.events == [("post", "hot"), SLEEP, ("post", "judge"), SLEEP, ("post", "digest")], "判斷送出過就等一次"
    assert _judge_lines(msgs) == [f"digest[道安政策] 相關性判斷沒有執行：{reason}；照現行選材"]
    assert [_titles(p) for p in _prompts(h, "digest")] == [CURRENT_TITLES]
    assert _writes(h.client) == BEFORE_DIGEST + CURRENT_WRITES
    assert "digest[道安政策] consumed=8" in msgs
    assert msgs[-1] == DONE


def test_judge_that_raises_falls_back_and_the_run_still_publishes(h, monkeypatch):
    def raising(articles, label):
        raise RuntimeError("GEMINI_API_KEY 環境變數未設定")

    monkeypatch.setattr(analyzer, "judge_digest_relevance", raising)
    msgs = h.run()
    assert _judge_lines(msgs) == ["digest[道安政策] 相關性判斷沒有執行：呼叫失敗：RuntimeError；照現行選材"]
    assert [_titles(p) for p in _prompts(h, "digest")] == [CURRENT_TITLES]
    assert _writes(h.client) == BEFORE_DIGEST + CURRENT_WRITES
    assert h.events == [("post", "hot"), SLEEP, ("post", "digest")], "判斷沒送出就不多等"
    assert msgs[-1] == DONE


def _swap_first_two(verdicts):
    verdicts[0]["link"], verdicts[1]["link"] = verdicts[1]["link"], verdicts[0]["link"]


@pytest.mark.parametrize("change, reason", [
    (_swap_first_two,
     "ValueError: 相關性判定對不上有效池：effective[0] 是 https://p/high，verdicts[0] 是 https://p/election"),
    (lambda v: v.pop(), "ValueError: 相關性判定比有效池少：effective[6]（https://p/parking）沒有判定"),
    (lambda v: v[0].pop("verdict"), "KeyError: 'verdict'"),
    (lambda v: v.__setitem__(0, None), "TypeError: 'NoneType' object is not subscriptable"),
], ids=["link-mismatch", "too-few", "missing-key", "not-a-dict"])
def test_pairing_failure_falls_back_to_the_current_selection_and_says_why(h, monkeypatch, change, reason):
    def judge(articles, label):
        verdicts = [{"link": a["link"], "verdict": "離題", "reason": f"{a['title']} 離題", "title_only": False}
                    for a in articles]
        change(verdicts)
        return verdicts, ""

    monkeypatch.setattr(analyzer, "judge_digest_relevance", judge)
    msgs = h.run()
    assert _judge_lines(msgs) == [f"digest[道安政策] 相關性判斷沒有執行：{reason}；照現行選材"]
    assert [_titles(p) for p in _prompts(h, "digest")] == [CURRENT_TITLES]
    assert _writes(h.client) == BEFORE_DIGEST + CURRENT_WRITES
    assert msgs[-1] == DONE


# ── 沒開判斷的類別、熱點桶與呼叫次數（FR-007、FR-008、SC-006）────────────────────

def test_category_without_the_judge_makes_no_call_and_prints_none_of_the_lines(h):
    h.config["category_digest"]["道安政策"] = {**POLICY, "relevance": False}
    msgs = h.run()
    assert _prompts(h, "judge") == []
    assert [m for m in msgs if "相關性" in m or "排除" in m] == []
    assert [_titles(p) for p in _prompts(h, "digest")] == [CURRENT_TITLES]
    assert _writes(h.client) == BEFORE_DIGEST + CURRENT_WRITES
    assert h.events == [("post", "hot"), SLEEP, ("post", "digest")]


def test_only_the_category_with_the_judge_is_judged_and_the_hot_bucket_is_unchanged(h):
    h.buffer = BUFFER + [WALK3, WALK2, WALK1]
    h.config["category_digest"]["行人事故"] = WALK
    msgs = h.run()
    on = {k: _prompts(h, k) for k in ("hot", "judge", "digest")}
    assert [p.splitlines()[0] for p in on["judge"]] == [JUDGE_HEAD], "開了判斷的那一類判 1 次，另一類 0 次"
    assert _judge_lines(msgs) == [SUMMARY, *EXCLUDED]
    assert _judge_lines(msgs, "行人事故") == []
    assert [_titles(p) for p in on["digest"]] == [ON_TOPIC_TITLES, ["斑馬線新標線試辦", "路口行人庇護島完工"]]
    h.config["category_digest"]["道安政策"] = {**POLICY, "relevance": False}
    h.run()
    assert _prompts(h, "hot") == on["hot"], "熱點桶的生成輸入跟判斷開不開無關"
    assert _prompts(h, "digest")[1] == on["digest"][1]


def test_category_with_the_judge_that_does_not_trigger_is_not_judged(h):
    h.config["category_digest"]["道安政策"] = {**POLICY, "trigger_count": 8}
    msgs = h.run()
    assert "digest[道安政策] pool=8 effective=7 threshold=8 → accumulate" in msgs
    assert _prompts(h, "judge") == []
    assert _judge_lines(msgs) == []


def test_digest_dropped_by_the_slot_cap_is_not_judged(h):
    h.buffer = BUFFER + [WALK3, WALK2, WALK1]
    h.config["category_digest"]["行人事故"] = {**WALK, "relevance": True}
    h.config["topic_scoring"]["max_hot_topics"] = 1
    h.run()
    assert [p.splitlines()[0] for p in _prompts(h, "judge")] == [JUDGE_HEAD], "席次只留道安政策，被擠掉的行人事故不判"
    assert [_titles(p) for p in _prompts(h, "digest")] == [ON_TOPIC_TITLES]


def test_judge_call_is_followed_by_one_rate_limit_delay(h):
    h.run()
    assert h.events == [("post", "hot"), SLEEP, ("post", "judge"), SLEEP, ("post", "digest")]


def test_dry_input_makes_no_judge_call(h):
    msgs = h.run("dry-input")
    assert TRIGGER in msgs
    assert h.calls == []
    assert _judge_lines(msgs) == []
    assert msgs[-1] == _end(0, 0)


def test_dry_full_counts_the_judge_call_in_its_closing_line(h):
    msgs = h.run("dry-full")
    assert [k for k, _ in h.calls] == ["hot", "judge", "digest"]
    assert _judge_lines(msgs) == [SUMMARY, *EXCLUDED]
    assert [_titles(p) for p in _prompts(h, "digest")] == [ON_TOPIC_TITLES]
    assert h.client.calls == []
    assert msgs[-1] == _end(3, 0)


def test_only_the_weekly_entry_and_the_measuring_script_call_the_judge():
    paths = [os.path.join(_ROOT, f) for f in os.listdir(_ROOT) if f.endswith(".py")]
    for top in ("src", "scripts"):
        for dirpath, _dirs, files in os.walk(os.path.join(_ROOT, top)):
            paths += [os.path.join(dirpath, f) for f in files if f.endswith(".py")]
    rel = {os.path.relpath(p, _ROOT).replace(os.sep, "/"): p for p in paths}
    assert {"main.py", "scripts/traffic_buffer.py", "src/analyzer.py"} <= set(rel), "掃到 FFXIV 週報、daily 與判斷本身"
    callers = set()
    for name, path in rel.items():
        with open(path, encoding="utf-8") as f:
            text = f.read()
        if any(not text[:m.start()].endswith("def ") for m in re.finditer(r"\bjudge_digest_relevance\(", text)):
            callers.add(name)
    assert callers == {"scripts/traffic_weekly_analysis.py", "scripts/measure_digest_relevance.py"}


# ── 設定與 workflow ────────────────────────────────────────────────────────

def _load(tmp_path, body):
    reset_caches()
    p = tmp_path / "pipeline_config.yml"
    p.write_text("category_digest:\n  道安政策:\n" + body, encoding="utf-8")
    try:
        return load_pipeline_config(str(p))["category_digest"]["道安政策"]
    finally:
        reset_caches()


@pytest.mark.parametrize("body, expected", [
    ("    trigger_count: 8\n", False),
    ("    relevance: true\n", True),
    ("    relevance: false\n", False),
])
def test_relevance_defaults_to_false_and_a_bool_passes_through(tmp_path, body, expected):
    assert _load(tmp_path, body)["relevance"] is expected


@pytest.mark.parametrize("value, shown", [("1", "1"), ('"true"', "'true'"), ("null", "None"), ("[true]", "[True]")])
def test_relevance_that_is_not_a_bool_is_rejected(tmp_path, value, shown):
    message = f"[pipeline_config] category_digest['道安政策'].relevance 必須為布林（true／false），目前為 {shown}（路徑："
    with pytest.raises(RuntimeError, match=re.escape(message)):
        _load(tmp_path, f"    relevance: {value}\n")


def test_example_config_writes_the_switch_off():
    with open(os.path.join(_ROOT, "config", "pipeline_config.example.yml"), encoding="utf-8") as f:
        assert yaml.safe_load(f)["category_digest"]["道安政策"]["relevance"] is False


@pytest.mark.parametrize("workflow", ["weekly-traffic.yml", "weekly-dry-run.yml"])
def test_analysis_step_passes_the_judge_model_variable_after_the_digest_one(workflow):
    with open(os.path.join(_ROOT, ".github", "workflows", workflow), encoding="utf-8") as f:
        jobs = yaml.safe_load(f)["jobs"].values()
    (env,) = [s["env"] for job in jobs for s in job["steps"] if s.get("run") == "python scripts/traffic_weekly_analysis.py"]
    keys = list(env)
    assert env["GEMINI_MODEL_RELEVANCE"] == "${{ vars.GEMINI_MODEL_RELEVANCE }}"
    assert keys.index("GEMINI_MODEL_RELEVANCE") == keys.index("GEMINI_MODEL_DIGEST") + 1
