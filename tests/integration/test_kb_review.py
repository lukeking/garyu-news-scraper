"""確認腳本 scripts/kb_review.py 對本機測試庫真的跑一次（spec 024 FR-008、FR-014）。
走 --target local，目的地檢查照常跑；造的列都以 PREFIX 開頭、收錄時間在 2099 年，前後各清一次。"""
import os
import sys

import pytest

_REPO = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, _REPO)
sys.path.insert(0, os.path.join(_REPO, "scripts"))

import kb_review  # noqa: E402

PREFIX = "確認腳本整合測試-"
TERM = PREFIX + "オメガ"
WEEK = "2099-W01-kb-review-test"
SINCE = "2099-01-01T00:00:00Z"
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
        c.table("articles").delete().eq("week_id", WEEK).execute()

    monkeypatch.setattr(kb_review, "_today", lambda: "2026-12-22")
    clean()
    yield c
    clean()


def _run(*argv):
    return kb_review.main(["--target", "local", *argv])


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


def test_migrate_lists_first_and_moves_only_with_apply(client, capsys):
    tw = PREFIX + "譯名"
    articles = client.table("articles").insert([
        {"week_id": WEEK, "title": "有譯名", "link": "https://example.com/kb-review-1", "content_type": "ffxiv",
         "analysis": {"summary": f"這篇有{tw}。"}},
        {"week_id": WEEK, "title": "沒有譯名", "link": "https://example.com/kb-review-2", "content_type": "ffxiv",
         "analysis": {"summary": "這篇沒有。"}},
    ]).execute().data
    [hit] = [a["id"] for a in articles if a["title"] == "有譯名"]
    base = {"en_term": "Omega", "category": "副本", "notes": "一句說明"}
    client.table(KB).insert([
        {"jp_term": PREFIX + "晚一微秒", "tw_term": tw, "auto_generated": True, "created_at": "2099-01-01T00:00:00.000001+00:00", **base},
        {"jp_term": PREFIX + "剛好在界線", "tw_term": "甲", "auto_generated": True, "created_at": "2099-01-01T00:00:00+00:00", **base},
        {"jp_term": PREFIX + "人工", "tw_term": "乙", "auto_generated": False, "created_at": "2099-01-02T00:00:00+00:00", **base},
    ]).execute()
    before = _rows(client, KB)

    assert _run("migrate", "--since", SINCE) == 0
    out = capsys.readouterr().out
    assert f"｜含這個譯名的文章 1 篇：{hit}\n" in out
    assert "[kb_review] 乾跑：要搬 1 列、不搬 0 列，沒有寫入；加 --apply 才搬" in out
    assert (_rows(client, KB), _rows(client, QUEUE)) == (before, [])

    assert _run("migrate", "--since", SINCE, "--apply") == 0
    moved = {"jp_term": PREFIX + "晚一微秒", "status": "suggested", "origin": "migrated", "suggested_tw": tw, **base,
             "article_ids": [hit], "deviation_reason": None, "suggested_run": None}
    assert _rows(client, QUEUE) == [moved]
    assert _rows(client, KB) == [r for r in before if r["jp_term"] != PREFIX + "晚一微秒"]

    assert _run("migrate", "--since", SINCE, "--apply") == 0, "重跑時沒有東西要搬"
    assert _rows(client, QUEUE) == [moved]


def test_migrate_finishes_a_row_left_between_the_two_writes(client):
    row = {"jp_term": TERM, "tw_term": PREFIX + "譯名", "en_term": "Omega", "category": "副本", "notes": "一句說明",
           "auto_generated": True, "created_at": "2099-01-02T00:00:00+00:00"}
    client.table(KB).insert(row).execute()
    half = {**SUGGESTED, "origin": "migrated", "suggested_tw": row["tw_term"], "deviation_reason": None, "suggested_run": None}
    client.table(QUEUE).insert(half).execute()
    assert _run("migrate", "--since", SINCE, "--apply") == 0
    assert (_rows(client, KB), _rows(client, QUEUE)) == ([], [{**half, "article_ids": []}])
