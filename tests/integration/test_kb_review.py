"""確認腳本 scripts/kb_review.py 對本機測試庫真的跑一次（spec 024 FR-008、FR-014）。
走 --target local，目的地檢查照常跑；造的列都以 PREFIX 開頭，前後各清一次。"""
import os
import sys

import pytest

_REPO = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, _REPO)
sys.path.insert(0, os.path.join(_REPO, "scripts"))

import kb_review  # noqa: E402

PREFIX = "確認腳本整合測試-"
TERM = PREFIX + "オメガ"
KB, QUEUE = "knowledge_base", "kb_review_queue"
SUGGESTED = {"jp_term": TERM, "status": "suggested", "suggested_tw": "歐米茄", "en_term": "Omega", "category": "副本",
             "notes": "一句說明", "deviation_reason": "玩家俗稱", "origin": "auto_kb", "article_ids": [3, 5], "suggested_run": "123"}


@pytest.fixture
def client(monkeypatch):
    from src.storage import _get_client
    c = _get_client()

    def clean():
        for table in (KB, QUEUE):
            c.table(table).delete().like("jp_term", PREFIX + "%").execute()

    monkeypatch.setattr(kb_review, "_today", lambda: "2026-12-22")
    clean()
    yield c
    clean()


def _run(*argv):
    try:
        return kb_review.main(["--target", "local", *argv])
    except SystemExit as exc:  # argparse 拒收參數
        return exc.code


def _rows(client, table):
    rows = client.table(table).select("*").like("jp_term", PREFIX + "%").order("jp_term").execute().data
    return [{k: v for k, v in r.items() if k not in ("id", "created_at", "updated_at")} for r in rows]


def _confirmed(**extra):
    return {"jp_term": TERM, "tw_term": "歐米茄", "en_term": "Omega", "category": "副本",
            "notes": "一句說明。2026-12-22 確認。", "auto_generated": False, **extra}


def test_confirm_moves_the_term_into_the_knowledge_base(client):
    client.table(QUEUE).insert(SUGGESTED).execute()
    assert _run("confirm", TERM) == 0
    assert (_rows(client, KB), _rows(client, QUEUE)) == ([_confirmed()], [])


def test_confirm_writes_the_changed_columns(client):
    client.table(QUEUE).insert(SUGGESTED).execute()
    assert _run("confirm", TERM, "--en", "Omega Protocol", "--category", "魔物", "--replace-notes", "換過的說明") == 0
    changed = _confirmed(en_term="Omega Protocol", category="魔物", notes="換過的說明。2026-12-22 確認。")
    assert (_rows(client, KB), _rows(client, QUEUE)) == ([changed], [])


def test_reject_clears_the_suggestion_and_the_term_can_still_be_confirmed(client):
    client.table(QUEUE).insert(SUGGESTED).execute()
    assert _run("reject", TERM) == 0
    cleared = dict.fromkeys(("suggested_tw", "en_term", "category", "notes", "deviation_reason"))
    assert _rows(client, QUEUE) == [{**SUGGESTED, "status": "rejected", **cleared}]
    assert _rows(client, KB) == []
    assert _run("confirm", TERM) == 2, "駁回的列沒有建議，要給譯名"
    assert _run("confirm", TERM, "--tw", "奧米加") == 0
    assert _rows(client, KB) == [_confirmed(tw_term="奧米加", en_term="", category="", notes="2026-12-22 確認。")]


def test_list_reads_the_real_table(client, capsys):
    client.table(QUEUE).insert(SUGGESTED).execute()
    assert _run("list") == 0
    assert f"  • {TERM}｜suggested｜auto_kb｜文章 2 篇｜建議：歐米茄（" in capsys.readouterr().out
