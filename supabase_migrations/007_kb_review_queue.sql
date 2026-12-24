-- Migration 007: auto-kb 的待確認佇列（spec 024 FR-007）
-- 模型的建議與還沒定稿的詞都在這裡；確認過的才進 knowledge_base。
-- 在 Supabase dashboard 的 SQL Editor 套用，要早於會寫它的 auto-kb 上線。

CREATE TABLE IF NOT EXISTS kb_review_queue (
  jp_term          TEXT        PRIMARY KEY,
  status           TEXT        NOT NULL CHECK (status IN ('unresolved', 'suggested', 'rejected')),
  suggested_tw     TEXT,
  en_term          TEXT,
  category         TEXT,
  notes            TEXT,
  deviation_reason TEXT,
  origin           TEXT        NOT NULL CHECK (origin IN ('auto_kb', 'migrated')),
  article_ids      BIGINT[],
  suggested_run    TEXT,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 只留 service_role，不建 policy。專案的預設權限也會授權給 anon、authenticated（docs/standing-cautions.md），
-- 所以明寫 REVOKE：別的 key 讀這張表要得到權限錯誤，不是 RLS 篩成的 0 列。
GRANT SELECT, INSERT, UPDATE, DELETE ON public.kb_review_queue TO service_role;
REVOKE ALL ON public.kb_review_queue FROM anon, authenticated;
ALTER TABLE public.kb_review_queue ENABLE ROW LEVEL SECURITY;

NOTIFY pgrst, 'reload schema';
