# Sign-off: accepted spec-wide gaps

受審的 SHA：`40a2d6708470d901e10e4965f9d8658f9b01c33f`

spec-wide review（`spec-reviewer`，2026-12-25）的 GAP 與 UNCOVERED 裡接受、不另補測試的那些，以及沒派給 reviewer、手臂已經有產出的列；重跑與處置在 `#294` 的內文「審核」。
FR-009、FR-011 的缺口與「Worker 其他路由」那一條呼叫者不在這裡：它們是 `tasks.md` 的 Phase 9（Convergence）。
沒派、手臂還沒有產出的四項（SC-003、SC-004、SC-005、FR-011 的畫面簽核）也不在這裡：沿用開著的 T023、T025，不另開 Convergence task（已定 2026-12-25）。

| id | 類型 | 由哪個手臂負責 | 接受 | 依據 |
|---|---|---|---|---|
| FR-014 | GAP | plan 宣告的量測（prod 執行）：搬移的程式隨 `migrate` 子指令拿掉（T033），沒有東西可測；2026-12-23 在 prod 搬了 15 列並讀回。確認時印文章清單那一半有測試咬得到 | 已定 2026-12-25 | `#285` 的留言（prod 執行的紀錄）、`#290` 內文、`#294` 內文「審核」 |
| `src/main.py:main` -> `src/main.py:_run`（KB MISS 的提示） | UNCOVERED | 不補：只是 log 裡給維護者的一句提示，不影響分析與寫入 | 已定 2026-12-25 | `#294` 內文「審核」 |
| `src/storage.py:supabase_api_key`、`src/analyzer.py:load_knowledge_base` -> `supabase_migrations/008_revoke_legacy_table_grants.sql` | UNCOVERED | 不補：008 的字面有測試釘住（多撤 `service_role`、少撤一張表都紅）；經呼叫者的那一段由 prod 讀回負責，2026-12-25 套用後 `service_role` 讀得到四張表、Worker 的端點 200（T036） | 已定 2026-12-25 | `#294` 內文「驗證」「審核」 |
| SC-001 | 未派 | 量測：T021，9 次 run 的待譯詞重放術語庫；2026-12-25 在受審的 SHA 重跑，數字與紀錄相同 | 已定 2026-12-25 | `#281` 內文、`#294` 內文「審核」 |
| SC-002 | 未派 | 量測：T022，實際呼叫 4 次的三種數字；2026-12-25 從留下的回應重算，與紀錄相同 | 已定 2026-12-25 | `#281` 內文、`#294` 內文「審核」 |
