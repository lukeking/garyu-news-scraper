# Sign-off: accepted spec-wide gaps

spec-wide review（`spec-reviewer`，受審 `4fa3050`，2026-12-12）的 GAP、MANUAL 與 UNCOVERED 裡接受、不另補測試的那些；重跑與處置在 `#261` 的內文「審核」。
FR-008、SC-002 的缺口不在這裡：它們是 `tasks.md` 的 Phase 9（Convergence）。

| id | 類型 | 由哪個手臂負責 | 接受 | 依據 |
|---|---|---|---|---|
| FR-011 | GAP | 區塊自己帶出處那一半有測試咬得到（契約範例的字面值）；報告引用時標出處那一半沒有 task 實作，T032 實測兩次都沒有，由 `GNS-20261212-32x` 的完成標準接 | 已定 2026-12-12 | `evaluation.md`「SC-004」、`#261` 內文「審核」 |
| FR-014 | GAP | 不補：要護的是正式週報不受影響，由 FR-013 的測試守（正式管線不 import `accident_site`、量測不寫入）；彙整那一半有測試。量測工具只量指名的報告，`--reports` 時不判一篇是不是事故（已定 2026-12-05），所以非事故的熱點也會定位 | 已定 2026-12-12 | `#261` 內文「審核」 |
| SC-001 | MANUAL | 實測：`evaluation.md`「SC-001 的結論」（T009～T014，爬到最上面一階） | 已定 2026-12-12 | `#261` 內文「審核」 |
| SC-004 | MANUAL | 實測：`evaluation.md`「SC-004」（T032，沒過）；報告標出處那一項由 `GNS-20261212-32x` 接 | 已定 2026-12-12 | `#261` 內文「審核」 |
| SC-005 | MANUAL | merge 後的讀回 T035（BACKLOG `GNS-20261205-gbp`） | 已定 2026-12-12 | `#261` 內文「審核」 |
| `scripts/replay_report_review.py:__main__` -> `main` | UNCOVERED | 不補：021 只改了 `main` 的費用那一行，沒有改回傳值；`sys.exit(main())` 是 021 之前就有的寫法 | 已定 2026-12-12 | `#261` 內文「審核」 |
