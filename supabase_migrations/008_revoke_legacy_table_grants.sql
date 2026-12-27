-- 既有三張表只留 service_role 的授權（spec 024 T035，已定 2026-12-24）。三張表開著 RLS、沒有 policy：
-- anon、authenticated 有授權時讀到的是 0 列，不是錯誤；撤掉之後是 42501 permission denied。
-- prod 用 Supabase connector 套用（2026-12-25）；本機由 scripts/setup_test_db.sh 套用，排在建這三張表的檔之後。
REVOKE ALL ON public.articles FROM anon, authenticated;
REVOKE ALL ON public.hot_topic_reports FROM anon, authenticated;
REVOKE ALL ON public.knowledge_base FROM anon, authenticated;
