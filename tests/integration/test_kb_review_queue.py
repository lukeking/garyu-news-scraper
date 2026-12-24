"""待確認佇列 kb_review_queue（migration 007，spec 024 FR-007）：對本機測試庫寫入再讀回。
連線由 tests/integration/conftest.py 強制指向本機；這支造的列都以 PREFIX 開頭，前後各清一次。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

PREFIX = "佇列整合測試-"
TERM = PREFIX + "オメガ"
CHECK_VIOLATION = "23514"
SUGGESTED = {
    "jp_term": TERM, "status": "suggested", "suggested_tw": "歐米茄", "en_term": "Omega", "category": "副本",
    "notes": "一句說明", "deviation_reason": "玩家俗稱", "origin": "auto_kb", "article_ids": [3, 5], "suggested_run": "123",
}


@pytest.fixture
def client():
    from src.storage import _get_client, is_configured
    if not is_configured():
        pytest.skip("Supabase not configured — set SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY")
    c = _get_client()

    def clean():
        c.table("kb_review_queue").delete().like("jp_term", PREFIX + "%").execute()

    clean()
    yield c
    clean()


def _rows(client):
    return client.table("kb_review_queue").select("*").like("jp_term", PREFIX + "%").execute().data


def test_a_full_row_is_written_and_read_back(client):
    client.table("kb_review_queue").upsert(SUGGESTED, on_conflict="jp_term").execute()
    [row] = _rows(client)
    assert row.pop("created_at") and row.pop("updated_at")
    assert row == SUGGESTED


@pytest.mark.parametrize("column, value", [
    ("status", "unresolved"), ("status", "suggested"), ("status", "rejected"),
    ("origin", "auto_kb"), ("origin", "migrated"),
])
def test_each_listed_status_and_origin_is_accepted(client, column, value):
    client.table("kb_review_queue").insert({**SUGGESTED, column: value}).execute()
    assert [r[column] for r in _rows(client)] == [value]


@pytest.mark.parametrize("column", ["status", "origin"])
def test_an_unlisted_status_or_origin_is_refused(client, column):
    from postgrest.exceptions import APIError
    with pytest.raises(APIError) as err:
        client.table("kb_review_queue").insert({**SUGGESTED, column: "confirmed"}).execute()
    assert err.value.code == CHECK_VIOLATION
    assert _rows(client) == []


def test_upsert_on_the_same_term_keeps_one_row(client):
    client.table("kb_review_queue").upsert(
        {"jp_term": TERM, "status": "unresolved", "origin": "auto_kb", "article_ids": [3]}, on_conflict="jp_term").execute()
    [before] = _rows(client)
    assert (before["suggested_tw"], before["deviation_reason"], before["suggested_run"]) == (None, None, None)
    client.table("kb_review_queue").upsert(SUGGESTED, on_conflict="jp_term").execute()
    [after] = _rows(client)
    assert (after["status"], after["suggested_tw"], after["article_ids"]) == ("suggested", "歐米茄", [3, 5])
    assert after["created_at"] == before["created_at"], "換成建議時保留第一次出現的時間"


def test_the_two_writes_for_unresolved_terms_leave_a_suggestion_alone(client):
    """auto-kb 的兩種寫法：建 unresolved 用 ignore_duplicates，已有的列只更新 article_ids 與 updated_at。"""
    client.table("kb_review_queue").upsert(SUGGESTED, on_conflict="jp_term").execute()
    client.table("kb_review_queue").upsert(
        {"jp_term": TERM, "status": "unresolved", "origin": "auto_kb", "article_ids": [9]},
        on_conflict="jp_term", ignore_duplicates=True).execute()
    client.table("kb_review_queue").update(
        {"article_ids": [3, 5, 8], "updated_at": "2026-12-22T00:00:00+00:00"}).eq("jp_term", TERM).execute()
    [row] = _rows(client)
    assert row.pop("created_at") and row.pop("updated_at") == "2026-12-22T00:00:00+00:00"
    assert row == {**SUGGESTED, "article_ids": [3, 5, 8]}
