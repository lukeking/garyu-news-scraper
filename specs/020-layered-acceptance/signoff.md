# Sign-off: accepted spec-wide gaps

spec-wide review（`spec-reviewer`，受審 `701a969`，2026-11-30）的 GAP、MANUAL 與 UNCOVERED 裡接受、不另補測試的那些；分級與重跑在 `#244` 的內文「審核」。
FR-005、FR-010、SC-003 的缺口不在這裡：它們是 `tasks.md` 的 Phase 8（Convergence）。

| id | 類型 | 由哪個手臂負責 | 接受 | 依據 |
|---|---|---|---|---|
| FR-011 | GAP | 規則文字：片 2＋3 的 cold review（`#242`）、修正片的 tdd-reviewer 與 cold review（`#244`）；User Story 2 的 Independent Test（T030，`#244` 重做） | 已定 2026-11-30 | `#244` 內文「審核」 |
| FR-012 | GAP | 同 FR-011 | 已定 2026-11-30 | `#244` 內文「審核」 |
| FR-013 | GAP | 同 FR-011 | 已定 2026-11-30 | `#244` 內文「審核」 |
| FR-014 | GAP | 同 FR-011 | 已定 2026-11-30 | `#244` 內文「審核」 |
| FR-015 | GAP | 同 FR-011；憲章列在 `.github/cold-review-paths`，之後改它的 PR 都要 cold review | 已定 2026-11-30 | `#244` 內文「審核」 |
| FR-016 | GAP | 同 FR-011；之後每個 spec 的 Constitution Check | 已定 2026-11-30 | `#244` 內文「審核」 |
| FR-017 | GAP | 同 FR-011；每一片的 PR 內文 | 已定 2026-11-30 | `#244` 內文「審核」 |
| FR-018 | GAP | 同 FR-011；片 4 的 T034（`#243` 移出 `GNS-20261114-bh8`、另開 `GNS-20261129-57k`） | 已定 2026-11-30 | `#244` 內文「審核」 |
| FR-019 | GAP | 同 FR-011；讀回那一片（Phase 7） | 已定 2026-11-30 | `#244` 內文「審核」 |
| FR-020 | GAP | 同 FR-011；讀回那一列的 `due:` 與 T039 | 已定 2026-11-30 | `#244` 內文「審核」 |
| FR-021 | GAP | 片 4 的 T033 對照表（`#243`） | 已定 2026-11-30 | `#244` 內文「審核」 |
| FR-022 | MANUAL | `#218` 上的不發布實跑留言（`evaluation.md`「`#218` 的接線（T023）」） | 已定 2026-11-30 | `#244` 內文「審核」 |
| SC-004 | GAP | 片 4 的 T033 對照表（`#243`） | 已定 2026-11-30 | `#244` 內文「審核」 |
| SC-005 | MANUAL | 每一片的 PR 內文（驗收範圍、驗法與結果） | 已定 2026-11-30 | `#244` 內文「審核」 |
| SC-007 | MANUAL | 讀回 T038（`GNS-20261108-2zc` 的 `tasks.md` 產生之後） | 已定 2026-11-30 | `#244` 內文「審核」 |
| SC-008 | GAP | 讀回 T039（讀回那一列的提醒響過一次的紀錄） | 已定 2026-11-30 | `#244` 內文「審核」 |
| `main.py` -> `src.main.main` | UNCOVERED | 根目錄的三行轉接，這個 spec 沒有改它；兩支正式週報每次都經過它 | 已定 2026-11-30 | `#244` 內文「審核」 |
| `scripts/traffic_buffer.py:main` -> `TrafficCategory.publish` | UNCOVERED | 每日那兩支測試把 `TrafficCategory` 換成 mock；`publish` 本身有直接的測試（`test_main_dry_run.py`） | 已定 2026-11-30 | `#244` 內文「審核」 |
| `src/analyzer.py:dedup_same_event` -> `_call_gemini` | UNCOVERED | 只有除錯腳本 `scripts/debug_dedup.py` 呼叫它，不在任何排程或不發布的路徑上 | 已定 2026-11-30 | `#244` 內文「審核」 |
