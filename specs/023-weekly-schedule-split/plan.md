# Implementation Plan: 週報錯開與驗收拆分

**Branch**: `023-weekly-schedule-split` | **Date**: 2026-12-19 | **Spec**: `specs/023-weekly-schedule-split/spec.md`
**Input**: Feature specification from `specs/023-weekly-schedule-split/spec.md`

## Summary

FFXIV 週報從週一改到週五，驗收拆成交通（週二）與 FFXIV（週六）兩支，各寫自己那張 Linear issue；FOCUS 拆成固定的 `CHECKS.md` 與兩份變動檔，過期提醒跟著各自的週報那天。
研究發現論壇的收集窗口固定在 ISO 週的週一，改週五會讓切換週整批論壇重複分析、平常週晚 4 天且被 RSS 只給 15 串擠掉；
窗口改以排程那一天為界、加切換用的起點下限（已定 2026-12-19，FR-014）。做法分四片：論壇窗口（程式）、新的 routine 檔（規則文字）、切換（排程與串接）、讀回。

## Technical Context

**Language/Version**: Python 3（GitHub Actions 上是 3.11）；routine 的指示是 Markdown，由 cloud routine 讀
**Primary Dependencies**: 既有的 collector（feedparser、requests、BeautifulSoup）；GitHub Actions；Claude cloud trigger（RemoteTrigger API）；Linear、Google Calendar connector
**Storage**: Supabase `articles`（不改 schema）；Linear issue（驗收報告）
**Testing**: `pytest tests/unit`（論壇窗口、workflow 對齊）；規則文字靠對需求審；排程與串接靠讀回真的 run
**Target Platform**: GitHub Actions（週報、dry-run）；Claude cloud routine（驗收、提醒）
**Project Type**: 排程的資料 pipeline ＋ 無人值守的驗收 routine
**Performance Goals**: 不適用；FFXIV 週報的耗時與呼叫數照現行上限（`timeout-minutes` 60、`ffxiv.max_selected` 60）
**Constraints**: routine 從 `main` 讀檔，改檔就是改 live 行為（research R6）；GitHub 排程常晚 4.5～13 小時（spec Assumptions）；改 trigger 與 Linear recurring 是對外動作，做之前問
**Scale/Scope**: 3 支 workflow、1 個窗口函式、4 支 trigger、2 個 recurring、routine 目錄 5 個新檔

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

照 `.specify/memory/constitution.md` 2.3.1 逐條對（設計前、設計後各一次，結果相同）：

- **I. Pipeline Integrity**：✅ 窗口設定不合法時 run 在收集前失敗並寫出變數與值；窗口是空的時印原因（`contracts/forum-window.md`）。不新增 stage。
- **II. Configuration over Code**：✅ 排程那一天與起點下限放在 workflow 的 env，跟 cron 同一個檔（Technology Constraints「schedules live in `.github/workflows/`」）；沒設時照現行。不動 prod 變數。
- **III. Idempotency & Deduplication**：✅ 同一個窗口重跑拿到同一批連結、upsert 同一列（spec 015 R1 不變）；跨週靠窗口首尾相接，切換週也是（FR-014）。去重的位置不變（`src/filter.py`）。
- **IV. Explicit Budgets**：✅ 切換週多一次 FFXIV 週報，生成式呼叫仍受 `ffxiv.max_selected` 上限；那次窗口只有 4 天。`timeout-minutes` 不變。
  記一筆既有的缺口、不在本 spec 改：cloud routine、Linear、Google Calendar 都不在 `docs/external-services.md`；本 spec 讓 routine 每週的 run 從 2 次變 4 次（驗收 1→2、提醒 1→2）。
- **V. Single Responsibility**：✅ 窗口在 collector 的論壇那一段，不跨模組。
- **VI. Knowledge Base Integrity**：✅ 不動；術語收錄由 FFXIV 週報跑完觸發，跟著改期（spec Assumptions）。
- **Operations & Deployment**：✅ 片 3 用不發布的 dry-run 驗設定接上（`quickstart.md` 片 3 第 6 步）。
- **Layered Acceptance**：✅ 照驗收範圍分四片，下一節；只有片 4 等真的 run，排在最後、不擋前三片。片 3 移出 BACKLOG 那一列並開讀回那一列（附 `due:`）。
  片 1 動到 `src/collector.py`，PR 內文要對憲章 I～III 寫出符合（Compliance review）；片 3 改 `src/analyzer.py` 的一行註解，同樣要寫。
- **Governance**：憲章 Layered Acceptance 的讀回條款寫死 `routines/weekly-verify/FOCUS.md`（`.specify/memory/constitution.md:286`），片 3 會刪掉那個檔。
  提案在片 2 修訂成新舊配置都成立的寫法（「那一支週驗收讀的 FOCUS 變動檔」），PATCH（2.3.1 → 2.3.2），PR 內文附 Sync Impact Report，走 cold review。

## Verification Arms

| id | arm, part by part | how, and who reads it |
|----|-------------------|-----------------------|
| FR-001 | test: cron 不變; measurement: 切換後兩週 | `tests/unit` 的 workflow 檢查鎖 `weekly-traffic.yml` 的 cron；讀回 SC-001 |
| FR-002 | test: cron、頁尾字句; measurement: 切換後兩週 | `tests/unit` 鎖 `weekly-ffxiv.yml` 的 cron 與 `pages/ffxiv/index.html` 不含「每週一」；讀回 SC-001 |
| FR-003 | test: 窗口首尾相接; measurement: 切換週兩次 run | `tests/unit/test_vb_forum_window.py`；讀回 SC-003 |
| FR-004 | procedure text; measurement | `VERIFY.md` 的本期與時點，對需求審（片 2 reviewer＋cold review）；讀回 SC-002 |
| FR-005 | procedure text; measurement | `VERIFY.md`「找 issue」「輸出」；讀回 SC-002 |
| FR-006 | procedure text | `README.md`「怎麼知道它沒跑」改成兩個時點；cold review 讀 |
| FR-007 | procedure text | `CHECKS.md` 每節標類別、對回現行來源；片 2 reviewer 讀 |
| FR-008 | procedure text | 檔案配置（research R6）；片 2 reviewer 讀 |
| FR-009 | procedure text; measurement | `REMIND.md`；讀回 SC-005 |
| FR-010 | procedure text | 每次改排程前在 PR 內文或切換紀錄寫出 research R5 那張表的那一列；main 讀 |
| FR-011 | procedure text; measurement | `README.md` 的 routine 設定；切換時 RemoteTrigger `get` 讀回，讀數寫進片 3 的 PR |
| FR-012 | procedure text | 切換那個 session 照 handoff 的期限程序處理；main 讀 |
| FR-013 | procedure text; measurement | `FOCUS-ffxiv.md` 切換週的一次性項目；讀回 SC-004 |
| FR-014 | test | `tests/unit/test_vb_forum_window.py`：`contracts/forum-window.md` 那張表的每一列、不合法的值、兩句 log |
| SC-001 | measurement | 片 4：`gh run list` 兩支週報兩週，寫進讀回那一列 |
| SC-002 | measurement | 片 4：四張 Linear issue 的寫入時間與內容 |
| SC-003 | measurement | 片 4：切換週兩次 FFXIV 的 `論壇窗口：` 那一行與 Lodestone 的分析標題 |
| SC-004 | measurement | 片 4：RemoteTrigger `list_runs` 與週六 M+5 那份報告 |
| SC-005 | measurement | 片 4：兩支提醒第一次的 run 結果 |

## 分片（憲章 Layered Acceptance）

| 片 | 驗收範圍 | 內容 | 驗證 | 等真的 run？ | merge 的時點 |
|---|---|---|---|---|---|
| 1 論壇窗口 | 功能本身 | 窗口函式加排程那一天與起點下限、讀兩個 env、不合法就失敗、兩句 log；測試 | `pytest tests/unit` | 不等 | 隨時；沒設 env 時行為不變 |
| 2 routine 的新檔 | 功能本身（規則文字） | `VERIFY.md`、`CHECKS.md`、`REMIND.md`、`FOCUS-traffic.md`、`FOCUS-ffxiv.md`；`.github/cold-review-paths`、`README.md`「切換中」；憲章讀回條款的 PATCH 修訂 | 對 FR-004～FR-009、FR-013 與 `contracts/verify-routine.md` 審；cold review | 不等 | 隨時；舊的 routine 不讀新檔 |
| 3 切換 | 排程與串接 | `weekly-ffxiv.yml` cron、三支 workflow 的窗口 env、頁尾字句、刪舊的三個檔與指向它們的現行指涉、README 的 routine 設定、移出 `GNS-20261204-cwk` 並開讀回那一列；repo 外：四支 trigger、兩個 recurring、FOCUS 滾到切換週 | workflow 測試；trigger 讀回；不發布的 dry-run 看到窗口那一行 | 排程本身等（放在片 4） | 週一 M 的 FFXIV run 起跑之後、週五 M+4 00:00Z 之前（`quickstart.md` 片 3） |
| 4 讀回 | 讀回 | SC-001～SC-005 | 讀切換週與下一週的真 run、Linear、trigger run | 等 | 週六 M+12 之後 |

- 片 1 與片 2 互不依賴，可以並行。片 3 要等兩片都 merge；切換週 M 在那之後由維護者選（research R5）。
- 「上線」：論壇窗口在片 3 merge 時上線（env 跟著 PR 一起設好）；驗收與提醒在第 1、2 步改、建 trigger 時上線（`quickstart.md` 片 3）。
- 讀回那一列的 `due:` 寫週六 M+12 之後；它是會自己響的提醒（憲章 Layered Acceptance）。

## Project Structure

### Documentation (this feature)

```text
specs/023-weekly-schedule-split/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── forum-window.md
│   └── verify-routine.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
src/collector.py                         # 片 1：論壇窗口
tests/unit/test_vb_forum_window.py       # 片 1
tests/unit/test_workflow_parity.py       # 片 3：三支 workflow 的窗口 env 相同（既有檢查涵蓋，必要時補）
.github/workflows/weekly-ffxiv.yml       # 片 3：cron、env
.github/workflows/weekly-traffic.yml     # 片 3：env（對齊）
.github/workflows/weekly-dry-run.yml     # 片 3：env（對齊）
.github/cold-review-paths                # 片 2、片 3
.github/cold-review-repo.md              # 片 3：routine 目錄的說明
.specify/memory/constitution.md          # 片 2：讀回條款不寫死 FOCUS.md（PATCH）
src/analyzer.py                          # 片 3：一行註解改指 CHECKS.md
tests/unit/test_embedding_retry.py       # 片 3：docstring 改指 CHECKS.md
pages/ffxiv/index.html                   # 片 3：頁尾
routines/weekly-verify/
├── VERIFY.md         # 片 2（新）
├── CHECKS.md         # 片 2（新）
├── REMIND.md         # 片 2（新）
├── FOCUS-traffic.md  # 片 2（新），之後每週滾
├── FOCUS-ffxiv.md    # 片 2（新），之後每週滾
├── README.md         # 片 2、片 3
├── PROMPT.md         # 片 3 刪
├── FOCUS.md          # 片 3 刪（切換前照舊每週滾）
└── FOCUS-CHECK.md    # 片 3 刪
specs/BACKLOG.md                         # 片 3：移出 GNS-20261204-cwk、開讀回那一列、其他列指到舊檔的現行指涉改指新檔
```

**Structure Decision**: 沿用既有的單一專案配置；routine 的檔都在 `routines/weekly-verify/`。

## Complexity Tracking

沒有違反憲章、需要說明的項目。
