"""術語收錄印出它讀到的模型設定（spec 020 SC-003、T046）：跑真的 main()，只換資料庫的 client 與 Gemini 的 HTTP。
預期的那一行用字面值寫；兩個模型變數每一案都明設或明刪，不吃本機 .env 的值。"""
import json
import logging
import os
import sys
from types import SimpleNamespace

import pytest

_REPO = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, _REPO)
sys.path.insert(0, os.path.join(_REPO, "scripts"))

import auto_kb  # noqa: E402

PREFIX = "術語收錄的模型設定："
START_FULL = "[不發布] 第二級：呼叫 LLM，不寫入、不發布"
START_INPUT = "[不發布] 第一級：只到入選，不呼叫生成式 LLM"
STOP = "[不發布] 第一級在 術語收錄 之前停下"
NO_SUPABASE = "SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY 未設定，中止"


class _Resp:
    def __init__(self, status_code=200):
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": "[]"}]}}]}


class _Query:
    def __init__(self, data):
        self.data = data

    def eq(self, _col, _val):
        return self

    def order(self, _col):
        return self

    def range(self, start, end):
        self.data = self.data[start:end + 1]
        return self

    def execute(self):
        return SimpleNamespace(data=self.data)


class _DB:
    """supabase client 的替身：術語庫與佇列是空的，articles 回 rows；insert、upsert、update 記在 writes。"""

    def __init__(self, rows):
        self.rows, self.writes = rows, []

    def table(self, name):
        return SimpleNamespace(
            select=lambda _cols: _Query(self.rows if name == "articles" else []),
            insert=lambda row: self.writes.append((name, row)) or _Query([]),
            upsert=lambda row, **_options: self.writes.append((name, row)) or _Query([]),
            update=lambda patch: self.writes.append((name, patch)) or _Query([]),
        )


def _model(post):
    return post["url"].rsplit("/", 1)[-1].split(":")[0]


@pytest.fixture
def h(monkeypatch, tmp_path, caplog):
    h = SimpleNamespace(posts=[], replies=[], db=None, exit="returned", msgs=[])

    def post(url, json=None, headers=None, timeout=None):
        h.posts.append({"url": url, "json": json, "timeout": timeout})
        return h.replies.pop(0) if h.replies else _Resp()

    monkeypatch.setitem(sys.modules, "supabase", SimpleNamespace(create_client=lambda url, key: h.db))
    monkeypatch.setitem(sys.modules, "requests", SimpleNamespace(post=post))
    monkeypatch.setattr(auto_kb.time, "sleep", lambda _s: None)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "fake-not-a-real-key")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-not-a-real-key")
    monkeypatch.setenv("ANALYSIS_OUTPUT_DIR", str(tmp_path))
    (tmp_path / "ffxiv_articles.json").write_text(
        json.dumps({"articles": [{"analysis": {"summary": "[[檔案裡的詞]]"}}]}, ensure_ascii=False), encoding="utf-8")

    def models(auto_kb_model, shared_model):
        for name, value in (("GEMINI_MODEL_AUTO_KB", auto_kb_model), ("GEMINI_MODEL_NAME", shared_model)):
            if value is None:
                monkeypatch.delenv(name, raising=False)
            else:
                monkeypatch.setenv(name, value)

    def run(mode):
        if mode is None:
            monkeypatch.delenv("GARYU_RUN_MODE", raising=False)
        else:
            monkeypatch.setenv("GARYU_RUN_MODE", mode)
        h.db = _DB([{"id": 1, "analysis": {"summary": "[[資料庫裡的詞]]"}}])
        h.posts.clear()
        h.exit = "returned"
        caplog.clear()
        with caplog.at_level(logging.INFO):
            try:
                auto_kb.main()
            except SystemExit as exc:
                h.exit = exc.code
            finally:
                h.msgs = [r.getMessage() for r in caplog.records]
        return h.msgs

    h.models, h.run = models, run
    models(None, None)
    return h


def _lines(msgs):
    return [m for m in msgs if m.startswith(PREFIX)]


@pytest.mark.parametrize("auto_kb_model, shared_model, sent_model, line", [
    ("gemini-3.8-pro", "gemini-3.8-flash", "gemini-3.8-pro",
     "術語收錄的模型設定：模型尾段=pro，maxOutputTokens=4096，timeout=60 秒（來源：GEMINI_MODEL_AUTO_KB）"),
    (None, "gemini-3.8-flash", "gemini-3.8-flash",
     "術語收錄的模型設定：模型尾段=flash，maxOutputTokens=4096，timeout=60 秒（來源：GEMINI_MODEL_NAME）"),
    ("", "gemini-3.8-flash", "gemini-3.8-flash",
     "術語收錄的模型設定：模型尾段=flash，maxOutputTokens=4096，timeout=60 秒（來源：GEMINI_MODEL_NAME）"),
    ("  ", "gemini-3.8-lite", "gemini-3.8-lite",
     "術語收錄的模型設定：模型尾段=lite，maxOutputTokens=4096，timeout=60 秒（來源：GEMINI_MODEL_NAME）"),
    (None, None, "gemini-2.5-flash",
     "術語收錄的模型設定：模型尾段=flash，maxOutputTokens=4096，timeout=60 秒（來源：預設）"),
    (None, " ", "gemini-2.5-flash",
     "術語收錄的模型設定：模型尾段=flash，maxOutputTokens=4096，timeout=60 秒（來源：預設）"),
    ("  gemini-3.8-pro\n", None, "gemini-3.8-pro",
     "術語收錄的模型設定：模型尾段=pro，maxOutputTokens=4096，timeout=60 秒（來源：GEMINI_MODEL_AUTO_KB）"),
], ids=["auto-kb-wins", "name-only", "auto-kb-blank", "auto-kb-spaces", "neither", "name-spaces", "auto-kb-padded"])
def test_line_names_the_model_tail_and_the_variable_it_came_from(h, auto_kb_model, shared_model, sent_model, line):
    h.models(auto_kb_model, shared_model)
    msgs = h.run("dry-full")
    assert _lines(msgs) == [line]
    assert [_model(p) for p in h.posts] == [sent_model]


def test_dry_full_prints_the_line_once_and_it_matches_what_is_sent(h):
    h.models("gemini-3.8-pro", None)
    h.replies = [_Resp(503), _Resp()]
    msgs = h.run("dry-full")
    line = "術語收錄的模型設定：模型尾段=pro，maxOutputTokens=4096，timeout=60 秒（來源：GEMINI_MODEL_AUTO_KB）"
    assert _lines(msgs) == [line], "一次 run 印一次，重試不再印"
    assert msgs[:2] == [START_FULL, line], "模型決定之後就印，在讀術語庫之前"
    tail = line.split("模型尾段=")[1].split("，")[0]
    assert len(h.posts) == 2, "503 之後重試一次，兩次都照同一組設定送"
    for p in h.posts:
        assert _model(p).endswith("-" + tail)
        assert p["json"]["generationConfig"]["maxOutputTokens"] == 4096
        assert p["timeout"] == 60
    assert h.exit == "returned"


def test_line_and_request_read_the_same_two_constants(h, monkeypatch):
    monkeypatch.setattr(auto_kb, "_MAX_OUTPUT_TOKENS", 1234)
    monkeypatch.setattr(auto_kb, "_TIMEOUT_SECONDS", 7)
    msgs = h.run("dry-full")
    assert _lines(msgs) == ["術語收錄的模型設定：模型尾段=flash，maxOutputTokens=1234，timeout=7 秒（來源：預設）"]
    assert [(p["json"]["generationConfig"]["maxOutputTokens"], p["timeout"]) for p in h.posts] == [(1234, 7)]


def test_formal_run_prints_the_same_line_once(h):
    h.models(None, "gemini-3.8-flash")
    msgs = h.run(None)
    line = "術語收錄的模型設定：模型尾段=flash，maxOutputTokens=4096，timeout=60 秒（來源：GEMINI_MODEL_NAME）"
    assert _lines(msgs) == [line]
    assert msgs[0] == line
    assert [_model(p) for p in h.posts] == ["gemini-3.8-flash"]
    assert [(table, row["jp_term"], row["status"]) for table, row in h.db.writes] == [
        ("kb_review_queue", "資料庫裡的詞", "unresolved")]


def test_line_is_printed_before_the_environment_checks(h, monkeypatch):
    monkeypatch.delenv("SUPABASE_URL")
    msgs = h.run("dry-full")
    line = "術語收錄的模型設定：模型尾段=flash，maxOutputTokens=4096，timeout=60 秒（來源：預設）"
    assert msgs[:3] == [START_FULL, line, NO_SUPABASE]
    assert (h.exit, h.posts) == (0, [])


def test_dry_input_does_not_print_the_line(h):
    h.models("gemini-3.8-pro", "gemini-3.8-flash")
    msgs = h.run("dry-input")
    assert msgs[:2] == [START_INPUT, STOP], "確實走了第一級"
    assert _lines(msgs) == []
    assert h.posts == []
