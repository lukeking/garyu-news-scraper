"""各呼叫端自己的模型變數（GNS-20261019-1vk）：驗 requests.post 實際收到的 url、payload、timeout。
沒設或空字串時退回 GEMINI_MODEL_NAME 那個模型；Gemini 一律換成假的，不碰網路。
"""
import logging
import os
import sys

import pytest
import yaml

_REPO = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, _REPO)
sys.path.insert(0, os.path.join(_REPO, "scripts"))

import auto_kb  # noqa: E402
from src import analyzer  # noqa: E402

BASE = "gemini-base-model"
FAKE_KEY = "fake-not-a-real-key"
ENV_NAMES = ("GEMINI_MODEL_HOT_TOPIC", "GEMINI_MODEL_DIGEST", "GEMINI_MODEL_FFXIV", "GEMINI_MODEL_AUTO_KB",
             "GEMINI_HOT_TOPIC_MAX_OUTPUT_TOKENS", "GEMINI_HOT_TOPIC_TIMEOUT_SECONDS", "GEMINI_MAX_OUTPUT_TOKENS")
ARTICLES = [{"title": "台中市科技執法上路", "summary": "台中市自下月起在三處路口啟用科技執法設備，取締闖紅燈與未禮讓行人。" * 5,
             "initial_quality_score": 8, "published": "2026-10-03T01:00:00+00:00", "link": "https://b"}]
FFXIV_ARTICLE = {"title": "t", "source": "s", "summary": "x", "link": "https://l", "content_type": "ffxiv"}


class _Resp:
    status_code = 200
    headers = {}
    text = ""

    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


@pytest.fixture
def sent(monkeypatch):
    """每次 requests.post 實際送出的模型、輸出上限、timeout。"""
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    monkeypatch.setattr(analyzer, "GEMINI_MODEL", BASE)
    monkeypatch.setattr(analyzer, "load_knowledge_base", lambda: {})
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    calls = []

    def fake_post(url, json=None, timeout=None, headers=None, **kwargs):
        calls.append({"model": url.rsplit("/", 1)[-1].split(":")[0], "timeout": timeout,
                      "max_tokens": json["generationConfig"]["maxOutputTokens"]})
        return _Resp({"candidates": [{"content": {"parts": [{"text": "### 回覆"}]}, "finishReason": "STOP"}]})

    monkeypatch.setattr(analyzer.requests, "post", fake_post)
    return calls


def _hot_topic():
    analyzer.analyze_hot_topic(ARTICLES, "道安政策 · 科技執法", "2026-10-05")


def _digest():
    analyzer.analyze_category_digest(ARTICLES, "道安政策 · 彙整", "2026-10-05")


def _ffxiv():
    analyzer.analyze_article(dict(FFXIV_ARTICLE), FAKE_KEY)


CALLERS = {"GEMINI_MODEL_HOT_TOPIC": _hot_topic, "GEMINI_MODEL_DIGEST": _digest, "GEMINI_MODEL_FFXIV": _ffxiv}


@pytest.mark.parametrize("env_name", sorted(CALLERS))
def test_each_caller_reads_only_its_own_model_variable(sent, monkeypatch, env_name):
    monkeypatch.setenv(env_name, "gemini-own-model")
    for call in CALLERS.values():
        call()
    used = dict(zip(CALLERS, (c["model"] for c in sent)))
    assert used == {name: ("gemini-own-model" if name == env_name else BASE) for name in CALLERS}


@pytest.mark.parametrize("value", [None, "", "   "])
def test_unset_or_blank_variable_falls_back_to_the_shared_model(sent, monkeypatch, value):
    for name in CALLERS:
        if value is not None:
            monkeypatch.setenv(name, value)
    for call in CALLERS.values():
        call()
    assert [c["model"] for c in sent] == [BASE, BASE, BASE]


def test_non_ffxiv_article_ignores_the_ffxiv_model(sent, monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL_FFXIV", "gemini-own-model")
    analyzer.analyze_article({"title": "t", "source": "s", "summary": "x", "link": "https://l"}, FAKE_KEY)
    assert sent[0]["model"] == BASE


def test_limits_stay_at_prod_values_when_nothing_is_set(sent):
    _hot_topic()
    _digest()
    assert [(c["max_tokens"], c["timeout"]) for c in sent] == [(8192, 120), (8192, 120)]


def test_hot_topic_has_its_own_output_cap_and_timeout(sent, monkeypatch):
    monkeypatch.setenv("GEMINI_HOT_TOPIC_MAX_OUTPUT_TOKENS", "65536")
    monkeypatch.setenv("GEMINI_HOT_TOPIC_TIMEOUT_SECONDS", "600")
    _hot_topic()
    _digest()
    assert [(c["max_tokens"], c["timeout"]) for c in sent] == [(65536, 600), (8192, 120)]


def test_hot_topic_cap_falls_back_to_the_shared_cap(sent, monkeypatch):
    monkeypatch.setenv("GEMINI_MAX_OUTPUT_TOKENS", "4096")
    _hot_topic()
    assert sent[0]["max_tokens"] == 4096


def test_invalid_hot_topic_number_keeps_the_default_and_says_so(sent, monkeypatch, caplog):
    monkeypatch.setenv("GEMINI_HOT_TOPIC_TIMEOUT_SECONDS", "ten minutes")
    with caplog.at_level(logging.WARNING):
        _hot_topic()
    assert sent[0]["timeout"] == 120
    assert "GEMINI_HOT_TOPIC_TIMEOUT_SECONDS" in caplog.text


def test_own_settings_leave_a_log_line_and_shared_settings_do_not(sent, monkeypatch, caplog):
    with caplog.at_level(logging.INFO):
        _hot_topic()
        assert "這條路徑自己的設定" not in caplog.text
        monkeypatch.setenv("GEMINI_MODEL_HOT_TOPIC", "gemini-4-own")
        _hot_topic()
    assert "這條路徑自己的設定：模型尾段=own，maxOutputTokens=8192，timeout=120 秒" in caplog.text


STOP = {"content": {"parts": [{"text": "回覆"}]}, "finishReason": "STOP"}
NO_USAGE = "Gemini 用量：模型尾段=own，輸入 沒有、輸出 沒有、思考 沒有 tokens，finishReason=STOP"


def _usage_lines(monkeypatch, caplog, *bodies, **settings):
    """_call_gemini 依序收到這些回應（數字是 HTTP 錯誤碼），回 (它回傳的, 用量那幾行)。"""
    replies = list(bodies)

    def fake_post(url, **kwargs):
        body = replies.pop(0)
        resp = _Resp(body)
        if isinstance(body, int):
            resp.status_code = body
        return resp

    monkeypatch.setattr(analyzer, "GEMINI_MODEL", BASE)
    monkeypatch.setattr(analyzer.requests, "post", fake_post)
    monkeypatch.setattr(analyzer.time, "sleep", lambda _s: None)
    with caplog.at_level(logging.INFO):
        text = analyzer._call_gemini("prompt", FAKE_KEY, **settings)
    return text, [r.getMessage() for r in caplog.records if r.getMessage().startswith("Gemini 用量")]


@pytest.mark.parametrize("body, line", [
    ({"candidates": [STOP], "usageMetadata": {"promptTokenCount": 1200, "candidatesTokenCount": 340, "thoughtsTokenCount": 56}},
     "Gemini 用量：模型尾段=own，輸入 1200、輸出 340、思考 56 tokens，finishReason=STOP"),
    ({"candidates": [STOP], "usageMetadata": {"promptTokenCount": 1200, "candidatesTokenCount": 340}},
     "Gemini 用量：模型尾段=own，輸入 1200、輸出 340、思考 沒有 tokens，finishReason=STOP"),
    ({"candidates": [STOP], "usageMetadata": {"candidatesTokenCount": 0, "thoughtsTokenCount": 56}},
     "Gemini 用量：模型尾段=own，輸入 沒有、輸出 0、思考 56 tokens，finishReason=STOP"),
    ({"candidates": [STOP], "usageMetadata": {"promptTokenCount": "1200", "candidatesTokenCount": None, "thoughtsTokenCount": True}},
     NO_USAGE),
    ({"candidates": [STOP], "usageMetadata": [1200, 340]}, NO_USAGE),
    ({"candidates": [STOP], "usageMetadata": None}, NO_USAGE),
    ({"candidates": [STOP]}, NO_USAGE),
    ({"candidates": [{"content": STOP["content"]}]}, NO_USAGE.replace("STOP", "沒有")),
], ids=["full", "no-thoughts", "no-prompt-and-zero", "not-numbers", "a-list", "null", "missing", "no-finish-reason"])
def test_usage_line_shows_each_number_or_says_it_is_missing_and_never_fails_the_call(monkeypatch, caplog, body, line):
    assert _usage_lines(monkeypatch, caplog, body, model="gemini-4-own") == ("回覆", [line])


@pytest.mark.parametrize("settings, printed", [
    ({}, 0), ({"timeout": 120}, 0), ({"model": BASE}, 0),
    ({"model": "gemini-4-own"}, 1), ({"max_output_tokens": 8192}, 1), ({"timeout": 121}, 1), ({"timeout": 119}, 1),
], ids=["shared", "default-timeout", "same-model", "own-model", "own-cap", "longer-timeout", "shorter-timeout"])
def test_usage_line_only_when_the_path_has_its_own_settings(monkeypatch, caplog, settings, printed):
    text, lines = _usage_lines(monkeypatch, caplog, {"candidates": [STOP]}, **settings)
    assert (text, len(lines)) == ("回覆", printed)
    assert caplog.text.count("這條路徑自己的設定") == printed, "兩行的條件相同"


def test_usage_line_once_per_200_and_not_for_an_error(monkeypatch, caplog):
    text, lines = _usage_lines(monkeypatch, caplog, 503, {"candidates": [STOP]}, model="gemini-4-own", retries=2)
    assert (text, lines) == ("回覆", [NO_USAGE])
    assert _usage_lines(monkeypatch, caplog, 503, 503, model="gemini-4-own", retries=2) == (None, [NO_USAGE]), "還是上一次的那一行"


def test_usage_line_is_printed_when_the_reply_has_no_text(monkeypatch, caplog):
    body = {"candidates": [{"finishReason": "MAX_TOKENS"}], "usageMetadata": {"promptTokenCount": 9, "thoughtsTokenCount": 65536}}
    assert _usage_lines(monkeypatch, caplog, body, max_output_tokens=65536) == (
        None, ["Gemini 用量：模型尾段=model，輸入 9、輸出 沒有、思考 65536 tokens，finishReason=MAX_TOKENS"])


@pytest.mark.parametrize("body, error", [({}, KeyError), ({"candidates": []}, IndexError), ({"candidates": None}, TypeError),
                                         ({"candidates": {"finishReason": "STOP"}}, KeyError),
                                         ({"candidates": ["x"]}, AttributeError), ([], TypeError)],
                         ids=["no-candidates", "empty-candidates", "null-candidates", "candidates-not-a-list",
                              "candidate-not-an-object", "a-list"])
def test_usage_line_leaves_the_failure_of_a_reply_without_candidates_as_it_was(monkeypatch, caplog, body, error):
    with pytest.raises(error):
        _usage_lines(monkeypatch, caplog, body, model="gemini-4-own")
    assert [r.getMessage() for r in caplog.records if "用量" in r.getMessage()] == [NO_USAGE.replace("STOP", "沒有")]


def test_analyze_all_log_names_the_model_the_batch_uses(sent, monkeypatch, caplog):
    monkeypatch.setenv("GEMINI_MODEL_FFXIV", "gemini-4-own")
    with caplog.at_level(logging.INFO):
        analyzer.analyze_all([dict(FFXIV_ARTICLE)], delay=0)
    assert "=== 開始 AI 分析，模型尾段=own，" in caplog.text


def test_analyze_all_log_names_the_shared_model_when_the_ffxiv_variable_is_blank(sent, monkeypatch, caplog):
    monkeypatch.setenv("GEMINI_MODEL_FFXIV", "")
    with caplog.at_level(logging.INFO):
        analyzer.analyze_all([dict(FFXIV_ARTICLE)], delay=0)
    assert sent[0]["model"] == BASE
    assert "=== 開始 AI 分析，模型尾段=model，" in caplog.text


@pytest.mark.parametrize("env_name, value", [
    ("GEMINI_HOT_TOPIC_TIMEOUT_SECONDS", "0"), ("GEMINI_HOT_TOPIC_TIMEOUT_SECONDS", "-5"),
    ("GEMINI_HOT_TOPIC_TIMEOUT_SECONDS", "nan"), ("GEMINI_HOT_TOPIC_TIMEOUT_SECONDS", "inf"),
    ("GEMINI_HOT_TOPIC_MAX_OUTPUT_TOKENS", "0"), ("GEMINI_HOT_TOPIC_MAX_OUTPUT_TOKENS", "-1"),
])
def test_hot_topic_number_that_is_not_positive_keeps_the_default_and_says_so(sent, monkeypatch, caplog, env_name, value):
    monkeypatch.setenv(env_name, value)
    with caplog.at_level(logging.WARNING):
        _hot_topic()
    assert (sent[0]["max_tokens"], sent[0]["timeout"]) == (8192, 120)
    assert f"{env_name}={value!r} 不是正數" in caplog.text


@pytest.mark.parametrize("article", [
    {"title": "t", "source": "s", "summary": "x", "link": "https://l"},
    dict(FFXIV_ARTICLE, source_type="youtube"),
])
def test_analyze_all_log_matches_what_non_ffxiv_branches_send(sent, monkeypatch, caplog, article):
    monkeypatch.setenv("GEMINI_MODEL_FFXIV", "gemini-4-own")
    with caplog.at_level(logging.INFO):
        analyzer.analyze_all([article], delay=0)
    assert sent[0]["model"] == BASE
    assert "=== 開始 AI 分析，模型尾段=model，" in caplog.text


@pytest.mark.parametrize("candidate", [
    {"finishReason": "MAX_TOKENS"},
    {"content": {}, "finishReason": "MAX_TOKENS"},
    {"content": {"parts": [{"thoughtSignature": "sig"}]}, "finishReason": "STOP"},
])
def test_response_without_text_returns_none_once_and_logs_the_reason(monkeypatch, caplog, candidate):
    posts = []

    def fake_post(url, **kwargs):
        posts.append(url)
        return _Resp({"candidates": [candidate]})

    monkeypatch.setattr(analyzer.requests, "post", fake_post)
    with caplog.at_level(logging.WARNING):
        assert analyzer._call_gemini("prompt", FAKE_KEY) is None
    assert len(posts) == 1
    assert f"回應沒有文字（finishReason={candidate['finishReason']}" in caplog.text


@pytest.mark.parametrize("own, shared, expected", [
    ("gemini-own", "gemini-shared", "gemini-own"),
    ("", "gemini-shared", "gemini-shared"),
    (None, "gemini-shared", "gemini-shared"),
    (None, None, "gemini-2.5-flash"),
])
def test_auto_kb_reads_its_own_model_variable_first(monkeypatch, own, shared, expected):
    for name, value in (("GEMINI_MODEL_AUTO_KB", own), ("GEMINI_MODEL_NAME", shared)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    assert auto_kb._gemini_model() == expected


@pytest.mark.parametrize("workflow, command, names", [
    ("weekly-ffxiv.yml", "python main.py", ["GEMINI_MODEL_FFXIV"]),
    ("weekly-traffic.yml", "python scripts/traffic_weekly_analysis.py",
     ["GEMINI_MODEL_HOT_TOPIC", "GEMINI_MODEL_DIGEST", "GEMINI_HOT_TOPIC_MAX_OUTPUT_TOKENS", "GEMINI_HOT_TOPIC_TIMEOUT_SECONDS"]),
    ("auto-kb.yml", "python scripts/auto_kb.py", ["GEMINI_MODEL_AUTO_KB"]),
])
def test_workflow_passes_each_variable_to_the_step_that_reads_it(workflow, command, names):
    with open(os.path.join(_REPO, ".github", "workflows", workflow), encoding="utf-8") as f:
        jobs = yaml.safe_load(f)["jobs"].values()
    env = next(s["env"] for job in jobs for s in job["steps"] if s.get("run") == command)
    assert {n: env.get(n) for n in names} == {n: "${{ vars.%s }}" % n for n in names}
