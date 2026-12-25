"""supabase_migrations/008：既有三張表只留 service_role 的授權（spec 024 T035）。"""

import os
import re

_REPO = os.path.join(os.path.dirname(__file__), "..", "..")
MIGRATION = "supabase_migrations/008_revoke_legacy_table_grants.sql"
CREATED_BY = {
    "articles": "db/supabase_schema.sql",
    "hot_topic_reports": "supabase_migrations/002_traffic_pipeline.sql",
    "knowledge_base": "db/knowledge_base.sql",
}


def _read(path):
    with open(os.path.join(_REPO, path), encoding="utf-8") as handle:
        return handle.read()


def test_migration_revokes_both_roles_on_each_table_and_nothing_else():
    """三張表開著 RLS、沒有 policy：有授權時錯的 key 讀到 0 列，撤掉才是權限錯誤。"""
    statements = [line for line in _read(MIGRATION).splitlines() if line.strip() and not line.startswith("--")]
    assert statements == [f"REVOKE ALL ON public.{table} FROM anon, authenticated;" for table in CREATED_BY]


def test_setup_script_applies_it_after_each_table_is_created():
    """排在建表的那一支前面，本機新庫上會撤一張還不存在的表。"""
    [block] = re.findall(r"^FILES=\(\n(.*?)^\)", _read("scripts/setup_test_db.sh"), re.M | re.S)
    files = [line.strip() for line in block.splitlines() if line.strip() and not line.strip().startswith("#")]
    assert files.count(MIGRATION) == 1, "setup_test_db.sh 的 FILES 要列這一支，而且只列一次"
    for table, creator in CREATED_BY.items():
        assert re.search(rf"CREATE TABLE (IF NOT EXISTS )?(public\.)?{table}\b", _read(creator), re.I), f"{creator} 沒有建 {table}"
        assert files.index(creator) < files.index(MIGRATION), f"{MIGRATION} 排在建 {table} 的 {creator} 之前"


def test_setup_script_grants_only_to_service_role():
    """腳本最後那段補授權若寫進別的角色，本機會把 008 撤掉的授權加回去。"""
    grants = re.findall(r"^(?:GRANT|ALTER DEFAULT PRIVILEGES) .*$", _read("scripts/setup_test_db.sh"), re.M)
    assert grants, "找不到腳本的補授權那一段：這條測試沒有東西可比"
    assert [line for line in grants if not line.endswith(" TO service_role;")] == []
