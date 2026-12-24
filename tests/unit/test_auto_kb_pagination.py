"""auto_kb 的兩個讀取查詢讀得到超過 1000 列（GNS-20261201-31s）；假 DB 照 PostgREST：每次最多回 cap 列，沒排序時每次順序不同。"""
import os
import sys
import types

import pytest

_REPO = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, _REPO)
sys.path.insert(0, os.path.join(_REPO, "scripts"))

import auto_kb  # noqa: E402


class _Query:
    def __init__(self, server, table, op, payload=None):
        self.server, self.table, self.op, self.payload = server, table, op, payload
        self.filters, self.order_col, self.offset, self.limit = {}, None, 0, None

    def eq(self, col, val):
        self.filters[col] = val
        return self

    def order(self, col):
        self.order_col = col
        return self

    def range(self, start, end):
        self.offset, self.limit = start, end - start + 1
        return self

    def execute(self):
        return types.SimpleNamespace(data=self.server.run(self))


class _Server:
    def __init__(self, cap, kb=(), articles=()):
        self.cap, self.reads = cap, 0
        self.rows = {"knowledge_base": [dict(r) for r in kb], "articles": [dict(a) for a in articles], "kb_review_queue": []}
        self.updates, self.inserted = [], []

    def table(self, name):
        return types.SimpleNamespace(
            select=lambda _cols: _Query(self, name, "select"),
            insert=lambda row: _Query(self, name, "insert", row),
            update=lambda patch: _Query(self, name, "update", patch),
        )

    def run(self, q):
        if q.op == "insert":
            self.inserted.append(q.payload)
            return []
        if q.op == "update":
            self.updates.append((q.filters["id"], q.payload))
            return []
        rows = [r for r in self.rows[q.table] if all(r.get(c) == v for c, v in q.filters.items())]
        if q.order_col is not None:
            rows.sort(key=lambda r: r[q.order_col])
        elif rows:
            shift = (self.reads * 37) % len(rows)
            rows = rows[shift:] + rows[:shift]
        self.reads += 1
        limit = self.cap if q.limit is None else min(q.limit, self.cap)
        return [dict(r) for r in rows[q.offset:q.offset + limit]]


@pytest.fixture
def run_main(monkeypatch):
    def _run(server):
        monkeypatch.setitem(sys.modules, "supabase", types.SimpleNamespace(create_client=lambda url, key: server))
        monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
        monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "fake-not-a-real-key")
        monkeypatch.setenv("GEMINI_API_KEY", "fake-not-a-real-key")
        monkeypatch.delenv("GARYU_RUN_MODE", raising=False)
        calls = []
        monkeypatch.setattr(auto_kb, "call_gemini", lambda terms, *a, **k: calls.append(sorted(terms)) or [])
        try:
            auto_kb.main()
        except SystemExit as exc:
            assert exc.code in (0, None), f"main() 以非零碼結束：{exc.code}"
        return calls
    return _run


def _ffxiv(aid, summary):
    return {"id": aid, "content_type": "ffxiv", "analysis": {"summary": summary}}


@pytest.mark.parametrize("cap", [1000, 300])
def test_every_one_of_1001_knowledge_base_terms_counts_as_known(run_main, cap):
    kb = [{"jp_term": f"語{i:04d}", "tw_term": f"詞{i:04d}"} for i in range(1001)]
    marked = " ".join(f"[[語{i:04d}]]" for i in range(1001))
    server = _Server(cap, kb=kb, articles=[_ffxiv(1, marked)])
    calls = run_main(server)
    assert calls == [], f"術語庫有列沒讀到，被當成未知又送了一次 Gemini：{calls[0][:3] if calls else ''}"
    assert server.updates == [(1, {"analysis": {"summary": " ".join(f"詞{i:04d}" for i in range(1001))}})]


@pytest.mark.parametrize("cap", [1000, 300])
def test_marker_in_each_of_1001_ffxiv_articles_is_found_and_patched(run_main, cap):
    articles = [_ffxiv(i, f"[[ララ]] 的故事 {i}") for i in range(1, 1002)]
    articles.append({"id": 1002, "content_type": "traffic", "analysis": {"summary": "[[ララ]]"}})
    server = _Server(cap, kb=[{"jp_term": "ララ", "tw_term": "拉拉"}], articles=articles)
    run_main(server)
    assert sorted(server.updates) == [(i, {"analysis": {"summary": f"拉拉 的故事 {i}"}}) for i in range(1, 1002)]


@pytest.mark.parametrize("cap", [1000, 300])
def test_select_all_reads_every_row_once_when_unordered_reads_shift(cap):
    server = _Server(cap, articles=[_ffxiv(i, "") for i in range(1, 2501)])
    rows = auto_kb._select_all(lambda: server.table("articles").select("id, analysis").eq("content_type", "ffxiv"), "id")
    assert [r["id"] for r in rows] == list(range(1, 2501))
