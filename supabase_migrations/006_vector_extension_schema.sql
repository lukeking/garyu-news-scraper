-- Migration 006: pgvector 搬到 extensions schema，跟 prod 一致
-- prod 2026-12-20 已從 dashboard 跑過 ALTER EXTENSION vector SET SCHEMA extensions;
-- 照 repo 重建的庫（本機測試庫）由 003 建在 public，這支把它搬過去；已經在 extensions 時不做事。

CREATE SCHEMA IF NOT EXISTS extensions;

DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM pg_extension e
    JOIN pg_namespace n ON n.oid = e.extnamespace
    WHERE e.extname = 'vector' AND n.nspname <> 'extensions'
  ) THEN
    ALTER EXTENSION vector SET SCHEMA extensions;
  END IF;
END $$;

-- PostgREST 的 schema cache 不會因為 ALTER EXTENSION 重載（docs/standing-cautions.md）
NOTIFY pgrst, 'reload schema';
