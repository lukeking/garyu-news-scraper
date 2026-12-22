# Quickstart: auto-kb 術語收錄的品質

## 片 1（`#281`）

1. `python -m pytest tests/unit -q`，看摘要行。
2. 突變（在 scratch 的副本或 worktree）：拿掉 `CONFIRMED_EXCEPTIONS` 的一組、拿掉使用情境、把人工與自動的判斷對調，各自紅一條；結果寫進 PR。
3. SC-001：用 9 次 run 的待譯詞與現在的術語庫重放（研究 R5、R8 的資料），逐詞比對附了什麼。
4. SC-002：估次數給維護者，同意後跑 4 次（研究 R8），三種數字逐次寫進 PR。

## 片 2

1. 本機：`npx supabase start`（輸出導到檔案，不讀進 transcript）→ `bash scripts/setup_test_db.sh` → `python -m pytest tests/integration -q`。
2. prod：在 dashboard 套 `007_kb_review_queue.sql`，唯讀查詢確認表、欄位、RLS、授權（只剩 `postgres` 與 `service_role`）。
3. merge 之後：`python scripts/kb_review.py --target prod migrate --since 2026-12-20T12:00:00Z` 先列出，對過再加 `--apply`；筆數與文章清單寫進 PR。
4. 確認一個詞：在 agent session 說「確認 X（譯名 Y）」→ agent 跑 `confirm` → `gh workflow run auto-kb.yml` → 讀回術語庫、文章、佇列。

## 片 3

1. `npm test`。
2. merge 部署後：`curl` `/api/term-pool?content_type=ffxiv`，筆數對 `kb_review_queue` 的唯讀查詢。
3. 切三個週次看術語池，截圖給維護者簽核。

## 片 4（讀回）

- 片 2 上線後第一次排程的 auto-kb：log 的計數、該 run 時段 `knowledge_base` 0 筆新增、文章 0 筆被未確認的建議修補、術語池列出新建議。
- 第一次確認之後：那個詞在術語庫、文章換成確認的譯名、術語池不再列它。
