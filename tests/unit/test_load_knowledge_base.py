"""`src/analyzer.py` 的 `load_knowledge_base` 只讀已確認的術語庫（spec 024 FR-009）：跑它真的本體，只換資料庫的 client。
假 DB 記下讀了哪些表，待確認佇列裡放著建議；連線設定是假值，漏換 client 也連不到真的資料庫。
"""
import os
import sys
from types import SimpleNamespace

import pytest

_REPO = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, _REPO)

from src import analyzer  # noqa: E402

CONFIRMED = [
    {"jp_term": "ララ", "tw_term": "拉拉菲爾族", "en_term": "Lalafell", "category": "種族"},
    {"jp_term": "エーテル", "tw_term": "乙太", "en_term": "Aether", "category": "世界觀"},
]
# 一筆是術語庫沒有的詞，一筆是已收錄的詞帶著另一個譯名：併進去時不論誰蓋誰都看得出來
SUGGESTED = [
    {"jp_term": "オメガ", "status": "suggested", "suggested_tw": "歐米茄", "en_term": "Omega", "category": "副本"},
    {"jp_term": "ララ", "status": "suggested", "suggested_tw": "拉拉族", "en_term": "Lala", "category": "俗稱"},
]


class _Query:
    """篩選、排序、分頁都收下但不影響結果；execute 才算讀了那張表，只回指名的欄。"""

    def __init__(self, db, table, cols):
        self.db, self.table, self.cols = db, table, [c.strip() for c in cols.split(",")]

    def __getattr__(self, name):
        return lambda *args, **kwargs: self

    def execute(self):
        self.db.reads.append(self.table)
        rows = self.db.rows.get(self.table, [])
        return SimpleNamespace(data=[dict(r) if self.cols == ["*"] else {c: r.get(c) for c in self.cols} for r in rows])


class _DB:
    def __init__(self):
        self.rows, self.reads = {"knowledge_base": CONFIRMED, "kb_review_queue": SUGGESTED}, []

    def table(self, name):
        return SimpleNamespace(select=lambda cols="*": _Query(self, name, cols))

    from_ = table

    def __getattr__(self, name):
        self.reads.append(f"client.{name}")
        return lambda *args, **kwargs: _Query(self, f"client.{name}", "*")


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "fake-not-a-real-key")
    monkeypatch.setattr(analyzer, "_KB_CACHE", None)
    fake = _DB()
    monkeypatch.setattr("supabase.create_client", lambda url, key: fake)
    return fake


def test_only_the_knowledge_base_table_is_read(db):
    analyzer.load_knowledge_base()
    assert set(db.reads) == {"knowledge_base"}, "週報的術語庫只能從 knowledge_base 讀"


def test_returned_terms_are_exactly_the_confirmed_rows(db):
    assert analyzer.load_knowledge_base() == {
        "ララ": {"tw": "拉拉菲爾族", "en": "Lalafell", "category": "種族"},
        "エーテル": {"tw": "乙太", "en": "Aether", "category": "世界觀"},
    }, "回傳的術語庫只能是已確認的列，不含佇列的建議"
