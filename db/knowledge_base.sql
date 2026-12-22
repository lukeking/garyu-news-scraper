-- knowledge_base：2026-12-22 從正式環境唯讀讀回的欄位（specs/024-auto-kb-term-quality/data-model.md）。
-- 正式環境的表是在 dashboard 建的，這份只給本機測試庫（scripts/setup_test_db.sh），不要套用到正式環境。
-- id 的預設值（nextval('knowledge_base_id_seq')）與 jp_term 的唯一鍵（knowledge_base_jp_term_key）同日從 pg_catalog 讀回。

CREATE TABLE IF NOT EXISTS knowledge_base (
  id             SERIAL      PRIMARY KEY,
  jp_term        TEXT        NOT NULL UNIQUE,
  tw_term        TEXT        NOT NULL,
  en_term        TEXT        NOT NULL DEFAULT '',
  category       TEXT        NOT NULL DEFAULT '',
  notes          TEXT        NOT NULL DEFAULT '',
  auto_generated BOOLEAN     NOT NULL DEFAULT FALSE,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
