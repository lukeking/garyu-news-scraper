# Tasks: auto-kb 術語收錄的品質

> Markers: [ ] not started · [-] implemented, awaiting review · [X] reviewed + verified (verification-only task: main-verified)

**Input**: Design documents from `specs/024-auto-kb-term-quality/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: 要寫。spec 的 FR-013 要求咬得到的測試；各層 runner 見 `CLAUDE.local.md`「測試」。

**順序**：片 2（US2）先 merge，片 1（US1，PR `#281`）等片 2 merge 之後更新到 `main` 再改，片 3（US3）最後（已定 2026-12-21）。

## Format: `[ID] [P?] [Story] [Req] Description`

## Phase 1: Setup

- [X] T001 記下基準：在 `024-auto-kb-term-quality` 跑 `python -m pytest tests/unit -q` 與 `npm test`，兩行摘要寫進片 2 的 PR 內文

## Phase 2: Foundational（片 2 的前提）

- [X] T002 [FR-007] 新增 `supabase_migrations/007_kb_review_queue.sql`（欄位、CHECK、RLS、`NOTIFY pgrst`，見 `contracts/review-queue.md`），`scripts/setup_test_db.sh` 的 FILES 加這一支
- [X] T003 [FR-007] 新增 `tests/integration/test_kb_review_queue.py`：表存在、`status`／`origin` 不合法時被拒、以 `jp_term` upsert 不重複（本機 Supabase 54331／54332）

## Phase 3: User Story 2 - 收錄前經人確認（片 2，P1，先 merge）

**Goal**: auto-kb 的回答只進 `kb_review_queue`；維護者在 agent session 確認才進 `knowledge_base`。
**Independent Test**: 不發布的跑法與假 client：術語庫 0 筆寫入、建議的詞 0 篇修補；確認一個詞後它進術語庫。

- [X] T004 [US2] [FR-007, FR-009, FR-010, FR-012] 先寫測試 `tests/unit/test_auto_kb_review_queue.py`（假 client）：沒有 `knowledge_base` insert；回答 upsert 成 `suggested`、帶 `deviation_reason`；`suggested`／`rejected` 不送模型；修補對照表不含這一次的回答；未解的詞 upsert 成 `unresolved`；已在術語庫的佇列列被刪；佇列讀不到時不送模型、不修補；`contracts/review-queue.md` 的 log 句子逐字
- [X] T005 [US2] [FR-007, FR-009, FR-010, FR-012] 照 `contracts/review-queue.md` 改 `scripts/auto_kb.py`，T004 轉綠；不發布的跑法照現行不寫任何表
- [X] T006 [P] [US2] [FR-008, FR-014] 先寫測試 `tests/unit/test_kb_review.py`：`--target` 跟連線主機對不上就拒跑；`confirm`（照建議、改譯名、`migrated` 改譯名時印文章）；`reject`；`list`；`migrate` 的選列（時間界、自動與人工、已在佇列）與不帶 `--apply` 不寫
- [X] T007 [US2] [FR-008, FR-014] 新增 `scripts/kb_review.py`，T006 轉綠
- [X] T008 [US2] [FR-007, FR-008] 修訂 `.specify/memory/constitution.md`：VI 兩句、Technology Constraints 一句、Operations & Deployment 一句（研究 R7），2.3.2 → 2.4.0，Sync Impact Report
- [X] T009 [US2] [FR-007] prod：片 2 merge 之前在 dashboard 套 `007_kb_review_queue.sql`，唯讀查詢讀回表、欄位、RLS、授權（T031 的 REVOKE 套用之後只剩 `postgres` 與 `service_role`），結果寫進 PR
- [X] T010 [US2] [FR-014] prod：片 2 merge 之後跑 `python scripts/kb_review.py --target prod migrate --since 2026-12-20T12:00:00Z`，對過清單再加 `--apply`；筆數與每一列的文章清單寫進 PR
- [X] T026 [US2] [FR-011, SC-005] 標記已從所有文章消失的 `unresolved` 列由 auto-kb 清掉（`contracts/review-queue.md` 第 6 步，已定 2026-12-22）：先在 `tests/unit/test_auto_kb_review_queue.py` 寫會紅的測試，再改 `scripts/auto_kb.py`；不發布的跑法不判斷這一項
- [X] T027 [US2] [FR-007, FR-012] `docs/dry-run.md` 跟著片 2 改：術語收錄不再寫術語庫、`auto_kb_entries.json` 是待確認的建議、不發布時佇列的句子、計數表的說明
- [X] T028 [US2] [FR-007, FR-008] `README.md` 跟著片 2 改：「FFXIV 知識庫」一節（auto-kb 只提出待確認的建議、確認與駁回用 `scripts/kb_review.py`、人工條目照舊直接寫）與模組表 `scripts/auto_kb.py` 那一列，加 `scripts/kb_review.py` 一列；`src/main.py` 的 `[KB MISS]` 提示句（還寫 auto-kb job 會收錄有把握的術語）一起改
- [X] T029 [US2] [FR-008, FR-014] 本機測試庫的 `knowledge_base` 表與確認腳本的整合測試（已定 2026-12-22）：新增 `db/knowledge_base.sql`（照 2026-12-22 從 prod 唯讀讀回的欄位，見 `data-model.md`），`scripts/setup_test_db.sh` 的 FILES 加這一支；新增 `tests/integration/test_kb_review.py`：`confirm`、`reject`、`migrate`（不帶與帶 `--apply`）對本機 54331 真的跑一次
- [X] T030 [US2] [FR-007] 不發布的前後計數加第八項 `kb_review_queue`（已定 2026-12-22）：`scripts/dry_run_counts.py`、`tests/unit/test_dry_run_counts.py`、`.github/workflows/weekly-dry-run.yml` 與它的 parity 測試、`docs/dry-run.md`；Supabase 的計數只認 `SUPABASE_SERVICE_ROLE_KEY`，不退回 `SUPABASE_KEY`（已定 2026-12-22）
- [X] T031 [US2] [FR-007] 新表只留 `service_role` 的授權（已定 2026-12-22）：`supabase_migrations/007_kb_review_queue.sql` 加 `REVOKE ALL … FROM anon, authenticated` 並更正註解，`tests/unit/test_auto_kb_review_queue.py` 釘住那一行；`docs/standing-cautions.md`「新表要在同一份 SQL 授權給 `service_role`」改成 2026-12-22 量到的事實；prod 套 REVOKE 之後的讀回記在 T009

## Phase 4: User Story 1 - 詞根一致性（片 1，PR `#281`，片 2 merge 之後）

**Goal**: 送模型時附詞根譯名、人工詞根的使用情境、已知例外與理由；偏離要寫理由；三態 log。
**Independent Test**: 用過去 9 次 run 的待譯詞重放現在的術語庫；造好的模型回答檢查三態。

- [X] T011 [US1] 把 `main` merge 進 `feat/kb-base-term-consistency`（`#281`），解衝突後跑一次全套，摘要行寫進 `#281` 內文
- [X] T012 [US1] [FR-001, FR-002, FR-003, FR-004, FR-013] 先寫測試 `tests/unit/test_term_consistency.py`：人工詞根附第一句；空白、「EN 直查」、以 ⚠️／日期／【 開頭的不附；自動詞根只有譯名；例外渲染在對應詞根底下；例外表 10 組每組有類別與理由
- [X] T013 [US1] [FR-001, FR-002, FR-003, FR-004] 照 `contracts/auto-kb-prompt.md` 改 `src/term_consistency.py`（例外表帶類別與理由、詞根段吃 notes 與 `auto_generated`），T012 轉綠
- [X] T014 [US1] [FR-005, FR-006, FR-015, FR-016] 先寫測試 `tests/unit/test_auto_kb_patching.py`：讀術語庫帶 notes 與 `auto_generated`；`deviation_reason` 進佇列、不進術語庫與 `auto_kb_entries.json`；三態與「附了 N 個詞根」的 log 逐字；prompt 的白名單含「魔物」、含技能名預設的規則
- [X] T015 [US1] [FR-005, FR-006, FR-015, FR-016] 改 `scripts/auto_kb.py`（prompt 規則 3 的欄位、規則 4 加「魔物」、技能名規則、三態報告讀片 2 的新建建議），T014 轉綠
- [X] T016 [US1] [FR-013] 在 scratch 的副本做突變：拿掉一組例外、拿掉使用情境、對調人工與自動、拿掉「魔物」，各自讓一條測試紅；結果寫進 `#281` 內文

## Phase 5: User Story 3 - 術語池不分週（片 3）

**Goal**: 術語池列出整個庫裡還沒定稿的詞，建議的譯名標成未確認。
**Independent Test**: `npm test`；部署後切三個週次，術語池相同。

- [X] T034 [US3] [FR-011] 先寫測試（`tests/js/` 的 `node --test`，已定 2026-12-24）：import `workers/api/src/index.js`、把 `fetch` 換成假的，鎖住 `contracts/term-pool-api.md` 的每一條——`content_type` 不是 `ffxiv` 回 400、依 `jp_term` 排序、`suggested_tw` 只在 `suggested` 時出現；契約的「讀全部列」讀成佇列超過單次回傳上限（1000 列，`GNS-20261103-f71` 小節 2026-12-14 的量測）時仍回全部列（讀法，2026-12-24）；Supabase 讀不到時回錯誤、不回空清單
- [X] T017 [US3] [FR-011] 在 `workers/api/src/index.js` 加 `GET /api/term-pool`（`contracts/term-pool-api.md`），T034 轉綠
- [X] T018 [US3] [FR-011] 先寫測試（`pages/shared` 的 `node --test`）：`renderTermPool` 讀端點、跟週次無關、建議標成未確認、端點失敗時不顯示並印原因
- [X] T019 [US3] [FR-011] 改 `pages/shared/app.js` 的 `renderTermPool` 與 `pages/shared/shared.css` 的未確認樣式，T018 轉綠
- [X] T032 [US2] [FR-008] 先寫測試再改 `scripts/kb_review.py` 的 `confirm`：確認時能改 `en_term`、`category` 與 notes（現在只能用 `--tw` 換譯名、用 `--note` 在 notes 後面加一句，其餘原樣帶進術語庫）；`contracts/review-queue.md` 與 FR-008 的字句（現在只寫可以改譯名）跟著改。起因：2026-12-23 確認遷移的 15 個詞時，三列的英文名、分類與 notes 要另寫腳本直接改（`#285` 留言 `issuecomment-7993842428`）。併進片 3 的 PR（已定 2026-12-23）
- [X] T033 [US2] [FR-014] 拿掉 `scripts/kb_review.py` 的 `migrate` 子指令（已定 2026-12-24）：「含這個譯名的文章」是字串比對，譯名是常用詞時會配到無關的文章（2026-12-23：`靈魂` 配到 5 篇，只有 1 篇是那個技能），而這個比對只存在 `migrate` 裡；遷移在 2026-12-23 做完，2026-12-24 讀 prod 的 `kb_review_queue` 是 0 列。先改測試（`migrate` 的測試拿掉，加一條這個子指令已不存在的測試），再拿掉程式、`contracts/review-queue.md` 的那一段（連同長度下限那個未定）與其他提到它的地方（先搜再改）。`confirm` 與 auto-kb 對 `origin = migrated` 的列的處理不動（提案：資料表的 CHECK 仍允許這個來源，拿掉要連 `scripts/auto_kb.py` 與 schema 一起改）。併進片 3 的 PR（已定 2026-12-23）
- [X] T020 [US3] 片 3 的 PR：`python3 ~/.agents/bin/backlog.py remove specs/BACKLOG.md GNS-20261203-95z`，同一個 PR 用 `backlog.py add` 開讀回那一列（`due:` 是片 3 merge 後第一次排程 auto-kb 的隔天）。讀回那一列是 `GNS-20261224-cbb`（`due: 2026-12-29`）；移出的那一節節尾 2026-12-20 還沒做的那一批搬進它的小節（已定 2026-12-24）

## Phase 6: Polish & Cross-Cutting

- [X] T021 [SC-001] main 用 9 次 run 的待譯詞重放現在的術語庫，逐詞比對附了什麼，數字寫進 `#281` 內文
- [X] T022 [SC-002, FR-005, FR-016] 估呼叫次數給維護者，同意後跑 4 次（研究 R8，那一批加幾個全漢字技能名），三種數字與技能名的建議逐次寫進 `#281` 內文
- [X] T023 [SC-005, FR-011] 片 3 部署後：`curl` `/api/term-pool?content_type=ffxiv` 的筆數對 `kb_review_queue` 的唯讀查詢；切三個週次截圖給維護者簽核（2026-12-28：兩邊都是同一組 68 個詞；切 W53、W52、W51 內容不變，簽核通過）
- [X] T024 spec-wide review（`speckit-implement` step 9a），在 T035 的 PR 跑（已定 2026-12-24：Phase 8 加進來之後，完成最後一個 task 的是那個 PR；片 3 的 PR 在「## 審核」寫自己兩個 review 單位的結果）（2026-12-25 跑完：受審 `40a2d67`，16 條 FR 有 3 個缺口、11 條呼叫者有 3 條沒有測試；處置在 Phase 9、`signoff.md` 與 `#294` 內文「審核」）

## Phase 7: Post-merge read-back

- [X] T025 [SC-003, SC-004, SC-005] 讀回：片 2 上線後第一次排程的 auto-kb（FFXIV 週報之後）的 log 計數、該 run 時段 `knowledge_base` 0 筆新增、文章 0 筆被未確認的建議修補、術語池列出新建議；第一次確認之後讀回術語庫、文章、術語池。結果寫進讀回那一列（`GNS-20261224-cbb`）與片 4 的 PR（2026-12-28 讀完：run `52233891871`；那一列已移出，全文用 `git log -S "GNS-20261224-cbb" -- specs/BACKLOG.md` 找）

## Phase 8: 既有三張表的授權（另一片、另一個 PR，已定 2026-12-24）

**Goal**: `articles`、`hot_topic_reports`、`knowledge_base` 只留 `service_role` 的授權，拿錯 key 讀到的是權限錯誤，不是 0 列。
**Independent Test**: 本機測試庫用 `anon` 讀這三張表得到 `42501`；prod 套用後讀回 `information_schema.role_table_grants`。

- [X] T035 新的 `supabase_migrations/008_*.sql`：撤掉 `anon`、`authenticated` 在 `articles`、`hot_topic_reports`、`knowledge_base` 的全部授權；`scripts/setup_test_db.sh` 的 FILES 加這一支；先寫測試（做法照 T031 對 `kb_review_queue` 的那一條）；`docs/standing-cautions.md`「這三張既有的表仍有這兩個角色的授權」那一句跟著改。開工前先查 repo 以外有沒有東西用這兩個角色讀這三張表（2026-12-24 只查了 repo 裡的程式：都經 `service_role`；2026-12-25 查了 prod 的 `pg_stat_statements`，讀數在 `#294` 內文「開工前的檢查」）
- [X] T036 prod 套用（開跑前要核可）並讀回授權，讀數寫進那個 PR 的內文（2026-12-25 套用並讀回，讀數在 `#294` 內文「驗證」）

## Phase 9: Convergence (spec-wide review @ 40a2d6708470d901e10e4965f9d8658f9b01c33f)

spec-wide review（`spec-reviewer`，2026-12-25）找到、要補測試的三個缺口（已定 2026-12-25）；接受不補的在 `signoff.md`，重跑與處置在 `#294` 內文「審核」。
三條補的是已經 merge 的片 2、片 3 的測試，不改行為；照憲章「Layered Acceptance」是修正片，自己一個 PR，不在 `#294`（已定 2026-12-25）。
同一個 PR 另外帶兩件：`#281` 補審要補的一條測試（T040，已定 2026-12-26，`#281` 的留言 `issuecomment-8071636393`）與三處舊說法（T041，已定 2026-12-25）。

**Goal**: 三個缺口與 `#281` 補審的那一條各有一條咬得到的測試；三處舊說法改成 008 之後的讀數。
**Independent Test**: 各自重現括號裡寫的改法，新測試紅；還原後綠。

- [X] T037 [FR-009] 測試：`src/analyzer.py` 的 `load_knowledge_base` 只讀 `knowledge_base`。跑它真的本體（client 換成假的、記下讀了哪些表），讀了 `kb_review_queue`、或把佇列的建議放進回傳的術語庫時要紅（2026-12-25 重現：加上讀佇列建議的一段，`tests/unit` 與 `tests/integration` 合計 2740 passed、1 skipped）
- [X] T038 [FR-011] 測試：Worker 的 `/api/term-pool` 向資料庫要的是整張佇列，不帶列的篩選。假的 PostgREST 要看得到請求的參數；端點多帶一個只回某種 `status` 的篩選時要紅（2026-12-25 重現：加 `status=eq.unresolved`，`tests/js/term-pool-api.test.mjs` 18 條全過）
- [X] T039 測試（spec-wide review 的呼叫者那一條：Worker 其他路由 → `default.fetch`）：在 Worker 層對 `/api/hot-topics`、`/api/feed.xml`、`/api/weeks/<週>` 各打一次，各自走到自己的處理函式。`/api/term-pool` 的路由條件放寬成吃掉其他 `/api/` 路徑時要紅（2026-12-25 重現：條件改成 `startsWith("/api/")`，`articles-api` 與 `term-pool-api` 兩支 37 條全過）
- [X] T040 [FR-004] 測試（`#281` 補審「例外掛在哪個詞根底下沒被測試鎖住」，已定 2026-12-26）：`src/term_consistency.py` 的 `attached_bases` 只把例外掛在名字完全相等的詞根底下。術語庫有 `ギルド`、待譯詞含 `ギルド` 時，`ギルド` 底下沒有「已知不適用」（fixture 的做法是提案）；比對放寬成子字串（`if base == jp` 改成 `if base in jp`）時要紅（2026-12-25 補審重現：改了之後片 1 的兩支測試仍是 `83 passed`）
- [X] T041 三處舊說法（已定 2026-12-25，只改註解與文件、不改行為）：`scripts/dry_run_counts.py` 的 `_fetchers` 那一行註解與 `docs/dry-run.md`「Supabase 的四張表只用 `SUPABASE_SERVICE_ROLE_KEY`」那一條，寫 `SUPABASE_KEY` 在正式資料庫讀到 HTTP 200、0 列；那是 2026-12-22 的讀數，008 撤授權之後是 HTTP 401、`42501`（`#294` 內文「驗證」、`docs/standing-cautions.md`）。`supabase_migrations/008_revoke_legacy_table_grants.sql` 的註解寫 prod 在 dashboard 套用；實際是 2026-12-25 用 Supabase connector 執行（`#294` 內文「驗證」）

## Dependencies & Execution Order

- T002 → T003 → T004 → T005 → T026 → T027；T006 → T007 → T029 → T028（可與 T004～T005 平行）；T030 在 T005 之後；T031 在 T009 套表之後；T008 跟 T005 同一個 PR；T009 在片 2 merge 之前，T010 在 merge 之後。
- 片 2 merge → T011 → T012～T016 → T021、T022 → `#281` merge。
- T017～T020 可在片 2 merge 之後開工；T032、T033 跟片 3 同一個 PR（已定 2026-12-23）；T023 在片 3 部署之後。T034 在 T017 之前；T035、T036 是另一個 PR，不擋片 3（已定 2026-12-24）。
- T025 最後，等真的 run。
- T037～T041（Phase 9）互不依賴，也不依賴 T023、T025；同一個修正片的 PR，不擋 `#294`。

## Parallel Example

```text
T004（auto-kb 的測試）與 T006（確認腳本的測試）不同檔，可以平行。
T012（term_consistency 的測試）與 T014（auto-kb 的測試）不同檔，可以平行。
T037（Python 的測試）與 T038、T039（Worker 的測試）不同檔、不同 runner，可以平行。
```

## Implementation Strategy

先做片 2（收錄改成經人確認），它擋住片 1 會放大的風險；片 1 接著補提示；片 3 最後換術語池的資料來源。每一片各自 PR、各自驗收。spec-wide review 的三個缺口（Phase 9）是修正片，另一個 PR。

## Review units

沒有 `Unchecked` 的假設（spec Assumptions 2026-12-21 全部 Checked）。

| unit | tasks | outcome | prerequisites | verification | review paths | merge／split 理由 |
|---|---|---|---|---|---|---|
| RU1 佇列與 auto-kb 改寫 | T002、T003、T004、T005、T026、T027 | auto-kb 的回答只進佇列、未解的詞進佇列、術語庫 0 寫入 | `main` | `pytest tests/unit`、`pytest tests/integration`（本機） | `supabase_migrations/007_*`、`scripts/setup_test_db.sh`、`scripts/auto_kb.py`、兩支新測試、`docs/dry-run.md`、`contracts/review-queue.md` | 表與寫它的程式是同一個結果 |
| RU2 確認腳本 | T006、T007、T028、T029 | 維護者能確認、駁回、遷移 | RU1 的表 | `pytest tests/unit/test_kb_review.py`、`pytest tests/integration/test_kb_review.py`（本機） | `scripts/kb_review.py`、兩支測試、`db/knowledge_base.sql`、`scripts/setup_test_db.sh`、`README.md`、`src/main.py`（一句 log）、`contracts/review-queue.md` | 結果獨立，驗收不靠 auto-kb |
| RU3 憲章 2.4.0 | T008 | 憲章字句跟收錄流程一致 | RU1 的設計 | 對需求審（cold review） | `.specify/memory/constitution.md`、`research.md` R7 | 規則字句，審法不同 |
| RU4 詞根一致性 | T011、T012、T013、T014、T015、T016 | 詞根段、例外、偏離、三態、白名單、技能名規則 | 片 2 已 merge | `pytest tests/unit`、突變紀錄 | `src/term_consistency.py`、`scripts/auto_kb.py`、兩支測試、`contracts/auto-kb-prompt.md` | 同一份 prompt 與同一個報告 |
| RU5 術語池 | T034、T017、T018、T019 | 術語池讀端點、不分週、建議標未確認 | RU1 的表 | `npm test`（Worker 端點的測試也在 `tests/js/`，已定 2026-12-24） | `workers/api/src/index.js`、`pages/shared/app.js`、`pages/shared/shared.css`、測試、`contracts/term-pool-api.md` | 端點與讀它的頁面是同一個結果 |
| RU8 不發布的第八項計數與新表授權 | T030、T031 | 不發布的前後比對涵蓋 `kb_review_queue`、Supabase 的計數只認 service role key；新表只留 `service_role` 的授權 | RU1 的表 | `pytest tests/unit/test_dry_run_counts.py`、`tests/unit/test_workflow_parity.py`、`tests/unit/test_auto_kb_review_queue.py`；prod 讀回授權 | `scripts/dry_run_counts.py`、`.github/workflows/weekly-dry-run.yml`、測試、`docs/dry-run.md`、`supabase_migrations/007_*`、`docs/standing-cautions.md` | 都在讓錯的 key 出聲，結果不靠確認腳本 |
| RU9 確認時改欄位與文章清單 | T032、T033 | 維護者確認時能改英文名、類別與 notes；`migrate` 與它的字串比對拿掉（已定 2026-12-24） | RU2 的腳本 | `pytest tests/unit/test_kb_review.py`、`pytest tests/integration/test_kb_review.py`（本機） | `scripts/kb_review.py`、兩支測試、`contracts/review-queue.md`、`spec.md` 的 FR-008、`plan.md` 的 FR-014 列、`quickstart.md`、`data-model.md`、`docs/dry-run.md` | 同一支腳本的兩個缺口，2026-12-23 確認 15 個詞時撞到 |
| RU10 既有三張表的授權 | T035 | 三張表只留 `service_role` 的授權 | `main` | 本機測試庫的測試；prod 讀回授權 | `supabase_migrations/008_*`、`scripts/setup_test_db.sh`、測試、`docs/standing-cautions.md` | 驗收的是 prod 權限與讀回，跟術語池無關，另一個 PR（已定 2026-12-24） |
| RU11 讀術語庫的一側與詞根比對 | T037、T040 | `load_knowledge_base` 讀了佇列、或 `attached_bases` 的詞根比對放寬成子字串時測試會紅 | `main` | `pytest tests/unit` | 新的測試（`tests/unit/test_load_knowledge_base.py`）、`tests/unit/test_term_consistency.py` | Python 那一層，跟 Worker 的兩條不同 runner；T040 也是替已 merge 的程式補一條咬得到的測試，併進來（2026-12-27） |
| RU12 Worker 的篩選與路由 | T038、T039 | 端點帶列的篩選、或新路由吃掉其他路由時測試會紅 | `main` | `npm test` | `tests/js/` 的 Worker 測試 | 同一支 Worker、同一個假 `fetch` |
| RU13 三處舊說法 | T041 | 註解與文件寫的讀數跟 008 之後的 prod 一致 | `main` | 對 `docs/standing-cautions.md` 的讀數讀；`pytest tests/unit`（釘住 008 字面的測試與註解閘照過） | `scripts/dry_run_counts.py`、`docs/dry-run.md`、`supabase_migrations/008_*` | 只改註解與文件，跟測試缺口不是同一個結果 |
| RU6（verification-only） | T001、T009、T010、T020、T021、T022、T023、T024、T036 | 基準、prod 套表與遷移、BACKLOG、量測、簽核、spec-wide review | 各自的片 | 讀回與量測的讀數寫進 PR | 各 PR 內文 | 只跑既有入口、改紀錄 |
| RU7（verification-only） | T025 | 上線後讀回 | 片 2、片 3 上線 | 讀指名的 run | 讀回那一列 | 等真的 run |
