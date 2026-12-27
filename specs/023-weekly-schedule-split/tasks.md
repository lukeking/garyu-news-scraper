# Tasks: 週報錯開與驗收拆分（GNS-20261204-cwk）

**Input**: `specs/023-weekly-schedule-split/`（spec.md、plan.md、research.md、data-model.md、contracts/、quickstart.md）
**Tests**: 照 plan「Verification Arms」：論壇窗口（FR-014、FR-003）與 workflow 的排程、窗口設定、頁尾字句（FR-001、FR-002）有單元測試；
規則文字對需求審；排程與串接、驗收報告、提醒靠讀回真的 run。

> Markers: [ ] not started · [-] implemented, awaiting review · [X] reviewed + verified (verification-only task: main-verified)

## Format: `[ID] [P?] [Story] [Req] Description`

- 三態：`[ ]` → `[-]` 實作完、等審 → `[X]` 審過且 main 複驗。驗證型 task（只跑既有入口、只寫紀錄）從 `[ ]` 直接翻 `[X]`；途中改了程式或設定就是實作，照常送審。
- 標 `[user]` 的要維護者本人：核可改 trigger、在 Linear 網頁上改 recurring。
- M＝切換週的週一，片 1、片 2 都 merge 之後由維護者選，最早 2027-01-04（research R5）。
- 在 Bash 裡不要點名 collector 那個模組的路徑（這台機器的 privacy plugin 會整個拒絕）；要讀用 Read，要搜用 `git grep` 加不含它的 pathspec。

## 分片與 PR（憲章「Layered Acceptance」，plan「分片」）

| PR 分支 | 片 | tasks | 驗收範圍 | 用什麼驗 | 要等實跑嗎 |
|---|---|---|---|---|---|
| `023-weekly-schedule-split` | 0 規劃、1 論壇窗口 | 規劃文件、T001～T002 | 文字；功能本身 | 對需求讀過；單元測試 | 不用 |
| `023-routine-files` | 2 routine 的新檔 | T003～T008 | 功能本身（規則文字） | 對需求與契約審；cold review | 不用 |
| `023-cutover` | 3 切換 | T009～T017 | 排程與串接 | workflow 測試；trigger 讀回；不發布的 dry-run | 排程本身等，放在讀回 |
| `023-linear-tool-wording` | 切換前的字句 | T019 | 功能本身（規則文字） | 對 research R9 的量測審；cold review | 不用 |
| `023-readback` | 讀回 | T018 | 讀回 | 切換週與下一週的真 run | 要 |

片 1 與片 2 沒有程式上的依賴，但 `tasks.md` 在片 0＋1 merge 之前只在這條分支上：片 2 的分支從這條分支的 tip 切，等片 0＋1 merge 之後合 `origin/main` 再開 PR（022 的做法）。
片 3 依賴片 1、片 2 都 merge，而且 merge 時點綁在切換週（`quickstart.md` 片 3）。`GNS-20261204-cwk` 那一列在片 3 的 PR 移出，同一個 PR 開讀回那一列；
片 0＋1、片 2 的 PR 內文寫明那一列為什麼還在。

---

## Phase 1: Setup

沒有：不加新的相依、不改專案結構。

---

## Phase 2: Foundational

沒有：三個 user story 的片各自成立，片 3 的依賴寫在片上。

---

## Phase 3: User Story 2 - FFXIV 週報改到週五，交通週報不動（Priority: P1）

**Goal**: FFXIV 週報週五跑，論壇窗口以週五為界，切換週不缺不重複。
**Independent Test**: `contracts/forum-window.md` 那張表逐列跑窗口；切換後第一個週五的 run 在週五起跑、`論壇窗口：` 那一行接在週一那次後面。

### 片 1：論壇窗口（`023-weekly-schedule-split`）

- [X] T001 [US2] [FR-014, FR-003] 先寫測試、確認紅：`tests/unit/test_vb_forum_window.py` 加 `contracts/forum-window.md`「窗口」那張表的六列（排程那一天、起點下限、空窗口）；
      兩個設定都沒設時現有案例不改就照過；不合法的值（`7`、`-1`、`x`、日期 `2027-13-01`）讓 FFXIV 的收集在抓任何來源之前失敗，錯誤訊息寫出變數名稱與值；
      窗口是空的時一個論壇版都不發請求、其他來源照收；兩句 log 逐字等於契約。
- [X] T002 [US2] [FR-014, FR-003] 實作：`src/collector.py` 的 `_forum_window` 加排程那一天與起點下限（預設等於現行）；兩個 env 在 FFXIV 收集開始前讀、驗（`main()` 先驗，`collect()` 再讀一次、照樣驗；環境在兩次之間不變。2026-12-20 照 Unit 1 review 改，原本寫「讀一次、驗一次」），
      不合法時的例外不能被逐來源的 `except` 吞掉，也不能被 `src/main.py` 逐類別的 `except`（`:92`）吞掉：那裡只記一行錯誤，只跑 FFXIV 的 run 照樣以 exit 0 結束。
      驗放在 `main()` 進 `_run` 之前、只在選到 FFXIV 時驗（提案，照 `:36` 模式與類別先驗的前例；2026-12-20 派工前改，原本寫讀與驗放在 `collect()` 或 collector 的進入點）；
      每次 run 印一行窗口；空窗口時印原因、不抓論壇版。

### 片 3 的 US2 部分：排程與頁尾（`023-cutover`）

- [ ] T009 [US2] [FR-001, FR-002, FR-014] 先寫測試、確認紅：新檔 `tests/unit/test_weekly_schedule.py`——`weekly-traffic.yml` 的 cron 是 `0 0 * * 1`、`weekly-ffxiv.yml` 的是 `0 0 * * 5`；
      三支 workflow（`weekly-traffic.yml`、`weekly-ffxiv.yml`、`weekly-dry-run.yml`）週報程式那一步的 `FFXIV_FORUM_WINDOW_WEEKDAY` 跟 `weekly-ffxiv.yml` cron 的星期幾指同一天
      （cron 的 `5` 對 `4`）、`FFXIV_FORUM_WINDOW_START` 是合法日期且三支相同；`pages/ffxiv/index.html` 不含「每週一」。
- [ ] T010 [US2] [FR-002, FR-014] `.github/workflows/weekly-ffxiv.yml` cron 改 `0 0 * * 5`（行尾註解跟著改）；三支 workflow 週報程式那一步加 `FFXIV_FORUM_WINDOW_WEEKDAY: "4"`、
      `FFXIV_FORUM_WINDOW_START: "<M>"`；`pages/ffxiv/index.html` 頁尾「每週一更新」改「每週更新」。
- [ ] T011 [US2] [FR-014, FR-010] 驗證型：片 3 merge 後、週五 M+4 00:00Z 之前手動觸發 `weekly-dry-run.yml`（`category` = `ffxiv`、`level` = `dry-input`）一次，
      log 有 `論壇窗口是空的：起點下限 <M> 不早於終點 <M−3>，這次不收論壇`；run ID 與那一行寫成片 3 PR 的留言。

**Checkpoint**: 窗口函式在片 1 merge 後就能用（沒設 env 時行為不變）；週五的排程在片 3 merge 後生效。

---

## Phase 4: User Story 1 - 兩份週報各自的驗收報告不互相覆寫（Priority: P1）🎯 MVP

**Goal**: 交通週二、FFXIV 週六各一支驗收，各寫各的 issue。
**Independent Test**: 切換週週二交通那張、週六 FFXIV 那張各自寫好，另一張沒被動到；週六那份含週一與週五兩次 FFXIV。

### 片 2：驗收的新檔（`023-routine-files`）

- [X] T003 [P] [US1] [FR-004, FR-005, FR-006, FR-013] 新檔 `routines/weekly-verify/VERIFY.md`：從 `PROMPT.md` 搬權限、INTEGRITY、ENVIRONMENT、OUT OF SCOPE，
      照 `contracts/verify-routine.md` 寫「本期」「找 issue」「輸出」與「交通」「FFXIV」兩節（各自的 run 清單；FFXIV 那節讀 `FOCUS-ffxiv.md` 一次性項目點名的 run）；
      常設檢查只寫「讀 `CHECKS.md` 標自己那一支的節」。`PROMPT.md` 不動。
- [X] T008 [US1] [FR-011] `.github/cold-review-paths` 加 `VERIFY`、`CHECKS`、`REMIND` 三個檔；`routines/weekly-verify/README.md` 的檔案表加五個新檔，
      寫明切換前舊的三個檔照舊被讀、新檔在切換時才接上（指到 `specs/023-weekly-schedule-split/quickstart.md` 片 3）。
      憲章 `.specify/memory/constitution.md` 讀回條款（第 286 行附近）改成不寫死 `FOCUS.md` 的寫法（「那一支週驗收讀的 FOCUS 變動檔」），PATCH 2.3.1 → 2.3.2、
      更新檔頭的 Sync Impact Report 與 `Last Amended`；PR 內文附 Sync Impact Report（憲章 Governance）。

### 片 3 的 US1 部分：切換驗收（`023-cutover`）

- [ ] T012 [US1] [FR-006, FR-008, FR-011] 刪 `routines/weekly-verify/PROMPT.md`、`FOCUS.md`、`FOCUS-CHECK.md`；`.github/cold-review-paths` 拿掉舊檔名；
      `routines/weekly-verify/README.md` 改成切換後的樣子：四支 routine 的設定（重建用，照 T013 讀回的值）、每週維護（兩份變動檔各自的期限）、
      怎麼知道它沒跑（交通週二晚上、FFXIV 週六晚上看自己那張 issue）；指向舊檔的現行指涉改指新檔：`.github/cold-review-repo.md` 那一段（連同「週三的過期檢查」）、
      `src/analyzer.py:309` 的註解與 `tests/unit/test_embedding_retry.py:117` 的 docstring（數 `[embedding] 生成失敗：` 的那一節在 `CHECKS.md`）、
      `specs/BACKLOG.md` 的兩段：`GNS-20261019-dkm`「重開條件」的執行者（拿 `FOCUS.md` 的前兩週判定）與「這份清單自己的訊號」（每週四讀、`FOCUS.md` 沒滾動），
      改成交通驗收週二、`FOCUS-traffic.md`（#275 cold review 補）。
      憲章的 provenance 與 `specs/0*` 的歷史紀錄不改。
- [ ] T013 [user] [US1, US3] [FR-010, FR-011] 切換操作（M＝2027-01-04，已定 2026-12-20；見 `quickstart.md` 開頭）：各支照 research R5 的逐支時段（已定 2026-12-22）：交通提醒在週一 M−7 那次跑完之後、週一 M 04:00Z 之前；
      交通驗收在週四 M−4 舊驗收跑完（RemoteTrigger `list_runs`）之後、週二 M+1 07:00Z 之前；FFXIV 兩支在各自的下限之後、第一次要跑之前。動手前先把 research R5 那張表填上實際日期寫進片 3 的 PR 內文，
      經維護者核可再照 `contracts/verify-routine.md`「四支 trigger」改兩支、建兩支；四支都用 `get` 讀回 cron、開場 prompt、connector、`next_run_at`，讀數寫進 PR 內文。
      手動 Run now 試提醒時注意：`REMIND.md` 以今天當本期，不在交通週一、FFXIV 週五跑會報過期，那是預期的，不是設定錯。
- [ ] T014 [user] [US1] [FR-005] Linear recurring：維護者在網頁上把交通那個改標題「週報驗收（交通）」、建 FFXIV 那個（到期週五、標題「週報驗收（FFXIV）」）；
      main 列出 project 的 issue（工具名照當時的 connector，research R9）讀回到期 M+4 那張是不是 recurring 建的、標題對不對——查證 spec Assumptions 的「recurring 能不能拆成兩個」；做不到就照記，驗收會自己建。

### 切換前：Linear 工具名的字句（`023-linear-tool-wording`）

- [X] T019 [US1] [FR-005] `routines/weekly-verify/VERIFY.md` 的「找 issue」與「寫入」、`contracts/verify-routine.md` 開場 prompt 的退路與「找 issue」一節：Linear 的操作改成寫要做的事
      （列出 project 的 issue、不用模糊搜尋判斷存在；一次寫入標題、內文、狀態），現行工具名只當例子（research R9，已定 2026-12-22）。`PROMPT.md` 不動。
      另一個 PR，cold review；在 T013 改交通驗收、建 FFXIV 驗收之前 merge（開場 prompt 的退路是 T013 貼進 trigger 的字），最晚週二 M+1 07:00Z。
      同一個 PR 另做（已定 2026-12-27；出自 `#287` 內文「沒有做、留作提案的」）：要驗的 run 裡嘗試次數大於 1 的列出來，並讀前一次嘗試的 `來源失敗` 行；改 `VERIFY.md`、`CHECKS.md`。前一次嘗試的失敗只記錄、不判 FAIL（已定 2026-12-27）。

**Checkpoint**: 驗收的新檔在片 2 merge 後就在 `main`，但沒有 routine 讀；T013 之後兩支驗收各讀各的。

---

## Phase 5: User Story 3 - FOCUS 拆成固定與變動，過期提醒跟著各自的驗收（Priority: P2）

**Goal**: 常設判斷在 `CHECKS.md`，每週數字交通、FFXIV 各一份，提醒各看各的。
**Independent Test**: 讓 `FOCUS-traffic.md` 停在上一週，週一的提醒推播並建日曆事件；`FOCUS-ffxiv.md` 已滾，週五的提醒只留一行。

### 片 2：FOCUS 與提醒的新檔（`023-routine-files`）

- [X] T004 [P] [US3] [FR-007, FR-008] 新檔 `routines/weekly-verify/CHECKS.md`：`PROMPT.md` 常設檢查 (A)(B) 與 `FOCUS.md` 各節的判斷句搬過來，每節標題寫交通或 FFXIV，
      同時讀兩支 log 的節拆成兩節；只搬不新增判斷，對不回來源的列在 PR 內文。`FOCUS.md` 不動。
- [X] T005 [P] [US3] [FR-008, FR-013] 新檔 `routines/weekly-verify/FOCUS-traffic.md`、`FOCUS-ffxiv.md`：`FOCUS.md` 的適用週、比較基準數字、L1 前兩週（交通）、還沒讀回的項目照類別分開；
      開頭寫明切換前不被讀、切換時滾到切換週（T015）；FFXIV 那份留「當週的一次性項目」一節，切換週用它點名週一那一次。
- [X] T006 [P] [US3] [FR-009] 新檔 `routines/weekly-verify/REMIND.md`：從 `FOCUS-CHECK.md` 改寫，照 `contracts/verify-routine.md`「過期提醒」（類別由開場 prompt 給、本期＝今天、期限是隔天 07:00Z）。
      `FOCUS-CHECK.md` 不動。
- [X] T007 [US3] [FR-007, FR-008] 對照：`CHECKS.md`、兩份變動檔與 `VERIFY.md` 合起來，涵蓋現在 `PROMPT.md` 與 `FOCUS.md` 的每一節（逐節列對照表寫進片 2 的 PR 內文），
      沒有一節兩支都漏、也沒有一節被兩支都做。

### 片 3 的 US3 部分：滾到切換週（`023-cutover`）

- [ ] T015 [US3] [FR-008, FR-012, FR-013] FOCUS 滾到切換週，照平常每週滾的 PR：`FOCUS-traffic.md` 適用週 M，週一 M 04:00Z 前 merge；
      `FOCUS-ffxiv.md` 適用週 M+4、一次性項目寫進週一 M 那次 FFXIV 週報的 run ID，週五 M+4 04:00Z 前 merge；兩個期限照 handoff 的期限程序問提醒。
      滾之前先把片 2 之後舊三檔的改動帶過來（提案，2026-12-20 片 2 加）：從片 2 PR 內文記的 blob（`PROMPT.md` `a1b8e7ccd0da`、`FOCUS.md` `de0cb214faa7`、
      `FOCUS-CHECK.md` `db32c6bfe3a7`，main `22e4f8e`）diff 到當時的版本，判斷句的改動進 `CHECKS.md`、`VERIFY.md`、`REMIND.md`（在片 3 的 PR，跟著它的 cold review），數字的改動進兩份變動檔。

**Checkpoint**: 片 3 之後兩支提醒各看各的變動檔。

---

## Phase 6: Polish & Cross-Cutting Concerns

- [ ] T016 `023-cutover` 的 PR：`python3 ~/.agents/bin/backlog.py remove specs/BACKLOG.md GNS-20261204-cwk`；
      其他列裡指到舊檔的現行指涉改指新檔（`specs/BACKLOG.md` 第 363、651、653、674 行附近，`backlog.py remove` 列出的殘留逐行判）；
      `backlog.py add` 開讀回那一列，觸發格寫 `due:` 週日 M+13，完成條件指到 T018。
- [ ] T017 驗證型：spec-wide review（`speckit-implement` step 9a）在片 3 轉 ready 之前跑一次，GAP 的處置寫進片 3 PR 的 `## 審核`。

---

## Phase 7: Post-merge read-back（切換之後）

- [ ] T018 [SC-001, SC-002, SC-003, SC-004, SC-005] 驗證型：週日 M+13 讀回 `quickstart.md`「片 4」那張表的每一條，結果寫進 `specs/023-weekly-schedule-split/readback.md`；
      讀完在讀回那個 PR 移出讀回那一列。讀之前先確認每一個要讀的 run 存在（憲章 Layered Acceptance）。

---

## Dependencies & Execution Order

- 片 0＋1（T001→T002）與片 2（T003～T008）互不依賴，可以並行；片 2 的 PR 在片 0＋1 merge 後才開（`tasks.md` 那時才在 `main`）。
- 片 2 內：T003～T006 不同檔，可並行；T007 在它們之後；T008 動 README 與憲章，跟 T003～T006 不同檔，可並行。
- 片 3 依賴片 1、片 2 都 merge，而且照 `quickstart.md` 片 3 的時序：T013 照 research R5 的逐支時段，T014 不必排在 T013 之後：FFXIV 的 recurring 在週五 M+4 之前建（第一張到期週五 M+4，research R5 那一列），
  交通的改名早晚都不影響認領（舊標題由交通驗收認領，已定 2026-12-22）；T015 的交通那份在週一 M 04:00Z 前；
  T009→T010、T012、T016 進 `023-cutover` 的 PR，週一 M 的 FFXIV run 起跑之後、週五 M+4 00:00Z 之前 merge（T012 的 README 等 T013 讀回的值）；T011 在 merge 之後、週五之前；T017 在 PR 轉 ready 之前。
- T019 是另一個 PR，在 T013 改交通驗收、建 FFXIV 驗收之前 merge（T013 把開場 prompt 的退路貼進 trigger）；晚了就在 merge 之後重貼兩支驗收的開場 prompt 並讀回。
  最晚週二 M+1 07:00Z（新的交通驗收第一次讀 `VERIFY.md` 的那一刻）。
- T018 在週日 M+13。

### Parallel Opportunities

- 片 1 與片 2 兩條 lane 檔案不相交（片 1：`src/`、`tests/unit/test_vb_forum_window.py`；片 2：`routines/weekly-verify/`、`.github/cold-review-paths`、憲章）。
- 片 2 內 T003、T004、T005、T006 各寫一個新檔。

---

## Review units

### Unit 1: 論壇窗口

- Tasks: T001、T002
- Outcome: 窗口照 `contracts/forum-window.md` 以排程那一天為界、有起點下限、空窗口不抓、不合法就在收集前失敗、兩句 log；沒設 env 時跟現行相同
- Prerequisites: 既有的 `_forum_window` 與 `_fetch_vb_forum`
- Verification: `tests/unit/test_vb_forum_window.py`（契約那張表每一列、不合法的值、兩句 log；不合法的值經 `main()` 真入口讓 run 以非零結束）、`tests/unit` 全套；把下限、星期幾、空窗口判斷、先驗各改壞一次要紅
- Review: `src/collector.py`（論壇那一段）、`src/main.py`（設定先驗）、`src/pipeline/ffxiv.py`（若讀設定放這裡）、`tests/unit/test_vb_forum_window.py`、`contracts/forum-window.md`
- Merge or split: 測試與實作是同一個結果；workflow 接上設定是片 3 的事（Unit 3），merge 時點不同
- Unchecked assumptions: 「Linear recurring 能不能拆成兩個」這裡查不到：要維護者在網頁上設，而且綁切換週，第一次查在 Unit 4 的 T014；
  「recurring 設定本身」同 T014；「fcg 之後日期可能再調」本 spec 查不到（fcg 還沒開 spec），fcg 開 spec 時再看

### Unit 2: routine 的新檔與憲章修訂

- Tasks: T003、T004、T005、T006、T007、T008
- Outcome: 五個新檔照 `contracts/verify-routine.md`，合起來涵蓋現行 `PROMPT.md`、`FOCUS.md`、`FOCUS-CHECK.md` 每一節；cold review 的路徑與 README 跟上；憲章讀回條款不寫死舊檔名
- Prerequisites: 現行三個檔；`contracts/verify-routine.md`
- Verification: T007 的逐節對照表；對 FR-004～FR-009、FR-013 審文字；cold review。這一層沒有 test runner（規則文字），是 `degraded`：沒有 RED、沒有突變
- Review: `routines/weekly-verify/`（五個新檔、README）、`.github/cold-review-paths`、`.specify/memory/constitution.md`、`contracts/verify-routine.md`
- Merge or split: 五個檔一起才是一套能被 routine 讀的指示；憲章修訂跟它們同一個 cold review 的 PR，因為改的是同一個「FOCUS 放哪裡」的規則
- Unchecked assumptions: none

### Unit 3: 切換的 repo 改動

- Tasks: T009、T010、T012、T016
- Outcome: FFXIV 週五排程、三支 workflow 接上窗口設定、頁尾字句、舊檔與它們的現行指涉清掉、README 寫切換後的四支 routine、BACKLOG 移出並開讀回那一列
- Prerequisites: Unit 1、Unit 2 merge；T013 讀回的 trigger 值（README 要用）
- Verification: `tests/unit/test_weekly_schedule.py`（cron 與窗口設定指同一天要能抓到不一致）、`tests/unit/test_workflow_parity.py`、`tests/unit` 全套；`git grep` 舊檔名只剩歷史紀錄；cold review（README、cold-review-repo）
- Review: `.github/workflows/`（三支）、`pages/ffxiv/index.html`、`routines/weekly-verify/`、`.github/cold-review-paths`、`.github/cold-review-repo.md`、`src/analyzer.py:309`、`tests/unit/test_embedding_retry.py`、`tests/unit/test_weekly_schedule.py`、`specs/BACKLOG.md`
- Merge or split: 同一個 PR 同一刻生效（週一 M 之後 merge）；repo 外的操作（Unit 4）時點不同、驗法不同
- Unchecked assumptions: none

### Unit 4: 切換操作（repo 外）

- Tasks: T013、T014、T015
- Outcome: 四支 trigger 照契約、兩個 recurring、兩份變動檔滾到切換週，時點照 research R5
- Prerequisites: Unit 2 merge（新檔在 `main`）；維護者核可與網頁操作
- Verification: RemoteTrigger `get` 讀回的值對契約；`list_issues` 讀回 FFXIV 那張；兩份變動檔的 merge 時間早於各自的提醒
- Review: 片 3 PR 內文裡的讀數、`contracts/verify-routine.md`、`FOCUS-traffic.md`、`FOCUS-ffxiv.md`
- Merge or split: 都是切換那幾天的操作，驗的是讀回的狀態，不是程式
- Unchecked assumptions: 「Linear recurring 能不能拆成兩個」與「recurring 設定本身」由 T014 查

### Unit 5: 設定接上（verification-only）

- Tasks: T011
- Outcome: merge 後的 dry-run 印出空窗口那一句
- Prerequisites: Unit 3 merge
- Verification: run 的 log
- Review: 片 3 PR 的留言
- Merge or split: 只跑既有入口、只寫紀錄
- Unchecked assumptions: none

### Unit 6: spec-wide review（verification-only）

- Tasks: T017
- Outcome: 每條 FR／SC 有咬得到的測試、量測或文字審核，GAP 有處置
- Prerequisites: Unit 1～Unit 4
- Verification: `speckit-implement` step 9a 的矩陣
- Review: 片 3 PR 的 `## 審核`
- Merge or split: 整個 spec 一次
- Unchecked assumptions: none

### Unit 7: 讀回（verification-only）

- Tasks: T018
- Outcome: SC-001～SC-005 的讀數
- Prerequisites: 切換週與下一週的 run 都跑完
- Verification: 讀 run、Linear、trigger 的 run 紀錄
- Review: `readback.md`、`specs/BACKLOG.md`
- Merge or split: 憲章要求讀回自成一片
- Unchecked assumptions: none

### Unit 8: Linear 工具名的字句

- Tasks: T019
- Outcome: `VERIFY.md` 的「找 issue」「寫入」、契約的「找 issue」一節與開場 prompt 的退路寫的是要做的事，現行工具名只當例子
- Prerequisites: research R9 的量測
- Verification: 對 research R9 與 `contracts/verify-routine.md` 審文字；cold review。規則文字沒有 test runner，是 `degraded`：沒有 RED、沒有突變
- Review: `routines/weekly-verify/VERIFY.md`、`contracts/verify-routine.md`
- Merge or split: 要在 T013 改、建兩支驗收之前 merge（最晚週二 M+1 07:00Z），片 3 的 PR 晚於那一刻，所以另一個 PR
- Unchecked assumptions: connector 之後會不會再改名查不到；字句寫成要做的事，就是為了不靠這個假設

## Implementation Strategy

1. 這條分支開 draft PR（片 0＋片 1）；片 1 走 delegated TDD。
2. 片 2 從這條分支切，跟片 1 並行；片 0＋1 merge 後合 `origin/main`、開 PR、cold review。
3. 兩片都 merge 後，維護者選切換週 M；照 `quickstart.md` 片 3 的時序做 Unit 4、merge Unit 3、跑 Unit 5，轉 ready 前跑 Unit 6。
4. 週日 M+13 讀回（Unit 7）。
