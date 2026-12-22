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

-- 新表不會自動授權給 Data API 的角色（docs/standing-cautions.md）；只給 service_role，不建 policy
GRANT SELECT, INSERT, UPDATE, DELETE ON public.kb_review_queue TO service_role;
ALTER TABLE public.kb_review_queue ENABLE ROW LEVEL SECURITY;

NOTIFY pgrst, 'reload schema';
