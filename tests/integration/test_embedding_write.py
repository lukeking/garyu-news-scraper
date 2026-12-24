"""Traffic buffer 寫入 embedding 的整合測試：經 src.storage 的真入口寫一筆 768 維向量再讀回。
連線由 tests/integration/conftest.py 強制指向本機測試庫。"""
import json
import os
import sys
import uuid

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))


@pytest.fixture(autouse=True)
def skip_without_supabase():
    from src.storage import is_configured
    if not is_configured():
        pytest.skip("Supabase not configured — set SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY")


def test_upsert_traffic_buffer_writes_768_dim_embedding():
    from src.storage import get_traffic_buffer, upsert_traffic_buffer

    link = f"https://example.com/traffic/embedding-{uuid.uuid4().hex}"
    vec = [round(0.001 * (i % 7 + 1), 3) for i in range(768)]
    article = {
        "title": "embedding 寫入測試文章",
        "source": "測試",
        "published": "2025-01-06T08:00:00+08:00",
        "summary": "測試 embedding 欄位的寫入與讀回。",
        "link": link,
        "major_category": "機車事故",
        "initial_quality_score": 0.5,
        "embedding": vec,
    }
    assert upsert_traffic_buffer([article], "2025-W03-test", max_age_weeks=8) == 1

    rows = [r for r in get_traffic_buffer(max_age_weeks=8) if r.get("link") == link]
    assert len(rows) == 1
    got = rows[0]["embedding"]
    if isinstance(got, str):
        got = json.loads(got)
    assert len(got) == 768
    assert got[:7] == pytest.approx(vec[:7])
