# Feature Specification: 週報錯開與驗收拆分

**Feature Branch**: `023-weekly-schedule-split`  
**Created**: 2026-12-19  
**Status**: Draft  
**Input**: BACKLOG `GNS-20261204-cwk`：兩支週報（交通、FFXIV）排在不同天，週驗收跟著拆成交通、FFXIV 各自在自己那支週報之後跑；FOCUS 拆成固定與變動兩部分。

## Clarifications

### Session 2026-12-19

- Q: `GNS-20261204-cwk` 原本定成等 `GNS-20261124-fcg` 的 spec 再做（已定 2026-12-17），這次要不要做？ → A: 這次做（已定 2026-12-19）。FFXIV 改成熱點分析之後耗時與驗收內容會變，到時排程可能再調。
- Q: 兩支週報與驗收各排哪天？ → A: 交通週報維持週一 00:00Z、驗收週二 07:00Z；FFXIV 週報改週五 00:00Z、驗收週六 07:00Z（已定 2026-12-19）。驗收排在週報的隔天，是為了避開 GitHub 排程的延遲（實際起跑比 cron 晚 4.5～13 小時）。
- Q: FOCUS 的固定部分與變動部分放哪裡？ → A: 兩部分都留在 repo、拆成兩類檔（已定 2026-12-19）：固定的是常設檢查的判斷，久久檢討一次；變動的是每週的基準數字，交通、FFXIV 各一份，由滾 FOCUS 的 session 維護。
- Q: 規模 → A: 走 SDD（已定 2026-12-19）：至少兩個 checkpoint（FFXIV 週報改期與切換；驗收拆兩支），切換時點有資料風險。
- Q: 切換那一週 FFXIV 週報怎麼排？ → A: 週一照舊排程跑、當週週五再照新排程跑，間隔 4 天（已定 2026-12-19）。間隔不拉長，漏收不靠「各來源撐得住 11 天」那個沒量過的假設；已分析的照現行的 link 去重不再分析（這個前提對論壇不成立，改靠窗口首尾相接，見下面論壇窗口那一條）；代價是那一週多一次 FFXIV 週報的用量。
- Q: 兩支驗收的報告怎麼放才不互相覆寫？ → A: 交通、FFXIV 各一張 issue，Linear recurring 跟著拆成兩個（已定 2026-12-19）。每支驗收只找、只寫自己那張；沒跑的那一支從它的 issue 還停在 Todo 看得出來。
- Q: 兩支驗收各自怎麼在 Linear 找到自己那張 issue？ → A: 同一個 project「News Scraper Weekly Verification」，標題「週報驗收（交通）」「週報驗收（FFXIV）」，到期日是各自週報跑的那一天（交通週一、FFXIV 週五）；驗收用 project＋到期日＋標題開頭找（已定 2026-12-19）。
- Q: 切換那一週的每一次週報 run，驗收要做到什麼程度？ → A: 交通週一、FFXIV 週一與週五三次，各被驗收恰好一次，FFXIV 週一那次也算（已定 2026-12-19）；怎麼排留給 plan。
- Q: 交通、FFXIV 各自的 FOCUS 過期提醒排在什麼時候？ → A: 各自週報跑的那天 04:00Z（交通週一、FFXIV 週五），也就是驗收前一天（已定 2026-12-19）；交通那支跟現在相同。
- Q: FFXIV 站頁尾的「每週一更新」怎麼改？ → A: 不寫星期幾，改成「每週更新」（已定 2026-12-19）：排程之後可能再調，頁面不跟著寫死。
- Q: 論壇的收集窗口固定在「執行那一週的週一往前 7 天」，FFXIV 改週五之後怎麼處理？ → A: 窗口改以週五為界，切換時加一個起點下限（已定 2026-12-19）。plan 的研究推翻了 FR-003 原本的前提「已分析的照 link 去重」：論壇項目不走標題指紋，同一個 ISO 週的兩次 run 拿到同一個窗口；不改窗口時，切換週週五會把整批論壇再分析一次，平常週論壇內容晚 4 天發，窗口內的串也會被 RSS 只給 15 串擠掉。

### Session 2026-12-22

- Q: 現有的兩支 routine 怎麼改？ → A: 兩支都留著改成交通那一支，FFXIV 各新建一支（已定 2026-12-22，`research.md` R1）。
- Q: 四支 routine 各在什麼時段改、建？ → A: 各排各的時段，不排成同一段（已定 2026-12-22，`research.md` R5）：交通提醒在週一 M−7 那次跑完之後、週一 M 04:00Z 之前；交通驗收在週四 M−4 那次跑完之後、週二 M+1 07:00Z 之前；FFXIV 兩支在第一次要跑之前、但不早到先空跑一次。週四 M−4 到週一 M 之間不保證有本機 session，要本機的步驟排在 12-28 下午到 12-30 與 01-04 到 01-05 15:00（台北）。
- Q: 四段開場 prompt 的字句？ → A: 骨架照 `contracts/verify-routine.md`：只帶讀哪個檔、驗哪一支，加讀不到時的退路（已定 2026-12-22）。Linear 的操作寫成要做的事、現行工具名只當例子；`PROMPT.md` 不動，`VERIFY.md` 與開場 prompt 的退路在切換前改（已定 2026-12-22，`research.md` R9）。
- Q: 標題還是「週報驗收」的 issue 由誰認領？ → A: 交通驗收（已定 2026-12-22）：舊標題只出現在到期週一的 issue 上。

## User Scenarios & Testing *(mandatory)*

### User Story 1 - 兩份週報各自的驗收報告不互相覆寫 (Priority: P1)

維護者每週讀兩份驗收報告：交通那份在週二、FFXIV 那份在週六。每一份只驗自己那支週報（交通那份另外驗前六天的 daily），報告寫好、看得到，不會被另一支驗收蓋掉。

**Why this priority**: 驗收拆開是這一列的核心；現在一支 routine 把整份報告覆寫進同一張 issue 的說明，兩支都寫同一張就會互相蓋掉，等於沒有驗收。

**Independent Test**: 在 FFXIV 週報改期之前就做得到：交通驗收改週二、FFXIV 驗收另開一支（還驗週一那一次 FFXIV 週報），兩份報告各自寫進去、讀回都完整。

**Acceptance Scenarios**:

1. **Given** 週一的交通週報與前六天的 daily 都跑完，**When** 週二 07:00Z 交通驗收跑，**Then** 報告只含交通週報與 daily 的檢查，寫進交通那份的位置，FFXIV 那份的內容不變。
2. **Given** FFXIV 週報跑完，**When** 週六 07:00Z FFXIV 驗收跑，**Then** 報告只含 FFXIV 週報的檢查，寫進 FFXIV 那份的位置，交通那份的內容不變。
3. **Given** 其中一支驗收沒跑或沒寫完，**When** 維護者在那一天晚上看，**Then** 那一份還停在未完成，看得出是哪一支沒跑。

---

### User Story 2 - FFXIV 週報改到週五，交通週報不動 (Priority: P1)

交通週報照舊每週一跑；FFXIV 週報改成每週五跑，兩支不再排在同一天。

**Why this priority**: 這一列要的是兩支週報排在不同天（已定 2026-12-04）；驗收跟著拆開才有意義。

**Independent Test**: 改期之後的第一個週五，FFXIV 週報在週五（UTC）起跑並成功；之後的週一沒有 FFXIV 週報，交通週報照舊。

**Acceptance Scenarios**:

1. **Given** 改期已上線，**When** 週五到了，**Then** FFXIV 週報在那一天起跑，交通週報不在那一天跑。
2. **Given** 改期已上線，**When** 週一到了，**Then** 只有交通週報跑。
3. **Given** 改期前最後一次 FFXIV 週報在週一跑過，**When** 改期後第一次 FFXIV 週報在週五跑，**Then** 兩次之間發布的 FFXIV 文章都收得到、已分析過的不再分析。

---

### User Story 3 - FOCUS 拆成固定與變動，過期提醒跟著各自的驗收 (Priority: P2)

常設檢查的判斷放在固定的檔，久久檢討一次；每週的基準數字放在變動的檔，交通、FFXIV 各一份。兩支驗收各讀固定的那份加上自己那份變動的；變動那份沒滾到本週時，在各自的驗收之前提醒維護者。

**Why this priority**: 拆開之後每週只要滾跟那支週報有關的數字；但不拆也能先跑起來，所以排在驗收與改期之後。

**Independent Test**: 讓交通那份變動的檔停在上一週，交通驗收前的檢查會提醒、寫出期限；FFXIV 那份已滾到本週時，FFXIV 驗收前的檢查不提醒。

**Acceptance Scenarios**:

1. **Given** 交通那份變動的檔停在上一週，**When** 交通驗收之前的檢查跑，**Then** 推播與日曆提醒都出現，寫出交通驗收的期限。
2. **Given** FFXIV 那份變動的檔已滾到本週，**When** FFXIV 驗收之前的檢查跑，**Then** 不提醒，只留一行「已更新」。
3. **Given** 固定的檔改了一條判斷，**When** 下一次兩支驗收跑，**Then** 兩支都照新的判斷做。

---

### Edge Cases

- 切換那一週：FFXIV 週報週一、週五各跑一次（間隔 4 天，FR-003）。週一那次的論壇窗口是上週一到這週一，週五那次是這週一到這週五（FR-014），所以週五那次收到的較少；非論壇來源兩次往回看的 7 天重疊 3 天，重疊的靠標題指紋不再分析。
- 切換那一週兩次 FFXIV 週報落在同一個 ISO 週：站上同一週的那一批合成一批（站台照週次向 Worker API 讀資料庫），不會蓋掉週一那一批。
- 交通驗收從週四提前到週二：切換那一週已經在週四驗過的那一期，不能在週二再驗一次、也不能被覆寫；FOCUS 滾到 12-28 那一份的期限（原本 12-31 07:00Z 前 merge）跟著改。
- GitHub 排程延遲到隔天（目前讀數最多約 13 小時）：週報在驗收時還沒跑完。照現行驗收的規則，寫出那一支還在跑／不存在，不寫成通過。
- 某一週沒有交通週報可驗（週報沒觸發、run 失敗）：交通驗收照常寫報告，不去讀 FFXIV 的。
- Linear recurring 產生的 issue 與驗收期待的不同（張數、日期）：驗收照現行「0 張就補建、2 張以上用編號最小的」的規則處理，並在報告第一行標出。

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: 交通週報 MUST 維持每週一 00:00Z 的排程。
- **FR-002**: FFXIV 週報 MUST 改成每週五 00:00Z 的排程；改期之後週一不再有 FFXIV 週報。FFXIV 站上說明更新時間的字 MUST 不寫星期幾（頁尾的「每週一更新」改成「每週更新」，已定 2026-12-19）。
- **FR-003**: 切換 MUST 不讓 FFXIV 的收集出現缺口或重複分析：改期前最後一次與改期後第一次 FFXIV 週報之間發布的文章都要收得到，已分析過的不再分析。切換那一週週一照舊跑、週五照新排程再跑一次（間隔 4 天，已定 2026-12-19）。論壇靠前後兩次的窗口首尾相接（FR-014），其他來源靠標題指紋。
- **FR-004**: 交通驗收 MUST 每週二 07:00Z 跑，驗同一週週一的交通週報與它前六天（週二到週日）的 daily；FFXIV 驗收 MUST 每週六 07:00Z 跑，驗同一週週五的 FFXIV 週報。
- **FR-005**: 兩支驗收的報告 MUST 各自完整保存，一支寫入不改另一支的內容：交通、FFXIV 各一張 issue，Linear recurring 跟著拆成兩個，每支驗收只找、只寫自己那張（已定 2026-12-19）。找的規則：同一個 project，標題「週報驗收（交通）」或「週報驗收（FFXIV）」開頭、到期日是自己那支週報跑的那一天（交通週一、FFXIV 週五）。交通那一支另外認領標題剛好是「週報驗收」的（recurring 改名之前產生的；已定 2026-12-22）。
- **FR-006**: 每支驗收沒跑或沒寫完時 MUST 看得出是哪一支：各自有一個維護者會去看的完成標記與偵測時間點（交通週二晚上、FFXIV 週六晚上）。
- **FR-007**: 驗收的常設檢查 MUST 只做跟自己那支週報有關的項目；現在常設檢查與 FOCUS 各節寫了讀哪一支，跟著歸到交通或 FFXIV 那一支。
- **FR-008**: FOCUS MUST 拆成固定（常設檢查的判斷）與變動（每週基準數字）兩類檔，變動的交通、FFXIV 各一份，都留在 repo；每支驗收只讀固定的那份與自己那份變動的。
- **FR-009**: FOCUS 過期的提醒 MUST 在各自週報跑的那天 04:00Z 觸發（交通週一、FFXIV 週五，已定 2026-12-19），只檢查自己那份變動的檔，提醒寫出那一支驗收的期限（交通週二 07:00Z、FFXIV 週六 07:00Z）。
- **FR-010**: 改任何排程（週報、驗收、過期提醒、Linear recurring）之前 MUST 寫出新排程第一次觸發的時間與那一刻程式認定的本期；本期已經被舊排程處理過的，切換排在舊排程那一次之後、下一次之前，或讓程式遇到已處理的期別時不覆寫。
- **FR-011**: 驗收 routine、過期提醒 routine 的排程與 Linear recurring 的週期與說明 MUST 跟 repo 裡的檔同一次改、改完讀回；README 的「routine 設定（重建用）」列出每一支的 ID、cron 與觸發用的 prompt。
- **FR-012**: 切換那一週，滾 FOCUS 的期限 MUST 照新的驗收時間重新寫明，並照 handoff 的期限程序處理提醒。
- **FR-013**: 切換那一週的每一次週報 run（交通週一、FFXIV 週一與週五）MUST 各被驗收恰好一次；FFXIV 週一那一次不能因為舊的驗收停了、新的只驗週五而沒人驗（已定 2026-12-19）。
- **FR-014**: 論壇的收集窗口 MUST 以 FFXIV 週報排程的那一天為界：每次收「上一個排程日 00:00Z 到這一個排程日 00:00Z」（週五排程時是上週五到這週五），並可設一個起點下限；切換週週五那次的窗口從切換週週一 00:00Z 開始，跟週一那次的窗口首尾相接（已定 2026-12-19）。沒設時照現行（以週一為界、沒有下限）；每次 run MUST 在 log 印出用的窗口，窗口是空的（下限在終點之後）時印出原因、不收論壇。

### Key Entities

- **週報 run**：交通、FFXIV 各一支 workflow 的一次執行；有排定的日期、實際起跑時間與結論。
- **驗收 routine**：無人值守的 cloud routine，照 repo 的常設指示驗一支週報，報告寫進 Linear。
- **驗收報告**：寫進 Linear project「News Scraper Weekly Verification」的一份報告，交通、FFXIV 每週各一張；以標題（「週報驗收（交通）」「週報驗收（FFXIV）」）加上到期日（那支週報跑的那一天）識別，有完成標記。
- **FOCUS 固定檔**：常設檢查的判斷，兩支驗收共用。
- **FOCUS 變動檔**：每週的基準數字與適用週，交通、FFXIV 各一份。
- **過期提醒**：驗收之前檢查變動檔的適用週，過期時推播並建日曆事件的 routine。

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 切換後連續 2 週，交通週報的 run 都在週一（UTC）起跑、FFXIV 週報的 run 都在週五（UTC）起跑，兩支沒有同一天的。
- **SC-002**: 切換後連續 2 週，每週兩份驗收報告都在排定那一天（交通週二、FFXIV 週六，UTC）寫進 Linear 並讀回完整；互相覆寫 0 次。
- **SC-003**: 切換那一次 FFXIV 週報：上一次 FFXIV 週報之後發布、來源列得出來的文章，漏收 0 篇；同一篇分析兩次 0 篇；兩次 run 印出的論壇窗口首尾相接（前一次的終點等於後一次的起點）。
- **SC-004**: 切換那一週的三次週報 run（交通週一、FFXIV 週一與週五）各被驗收恰好一次：沒被驗的 0 次、同一次被驗兩次或報告被覆寫 0 次。
- **SC-005**: 切換後第一次各自的過期提醒：變動檔沒滾時提醒、已滾時不提醒，兩支各對 1 次（讀它們的執行紀錄）。

## Assumptions

- 交通週報實際起跑 04:34～11:25Z、跑 3～6 分鐘；FFXIV 06:30～13:06Z 起跑、跑 6～27 分鐘。Checked: `gh run list --workflow weekly-traffic.yml`、`weekly-ffxiv.yml`（2026-12-19 讀，11-23～12-14 各 4 次）。
- 兩支週報的 cron 現在都是 `0 0 * * 1`。Checked: `.github/workflows/weekly-traffic.yml:5`、`weekly-ffxiv.yml:5`（`origin/main` `36b927a`）。
- FFXIV 週報是逐篇流程：收集、逐篇分析、發布，沒有「週」的概念，也不寫 `hot_topic_reports`。Checked: `main.py` 呼叫 `src.main.main`；`src/pipeline/ffxiv.py:39-44` 是 `analyze_all` 與 `publish`。
- 驗收 routine 執行時從 `main` 讀 `PROMPT.md` 與 `FOCUS.md`。Checked: `routines/weekly-verify/README.md:14`。
- 驗收 routine 是 `trig_01CwfWU47Bh7w5r8NFKGQCED`（cron `0 7 * * 4`，Linear connector，開場 prompt 指向 `PROMPT.md`）；過期提醒是 `trig_01FZbTNiS7Sh4db8FucgSPsd`（cron `0 4 * * 1`，Google Calendar connector，開場 prompt 指向 `FOCUS-CHECK.md`）。Checked: 2026-12-19 用 RemoteTrigger `get` 讀兩支（下一次 12-24 07:00Z、12-21 04:08Z）；開場 prompt 跟 README 的重建用文字有一處不同，提醒那支讀不到檔時的訊息還寫「週三」。
- Linear recurring 每週產生一張標題「週報驗收」、`dueDate` 是那個週一的 issue，提早一週（週一約 16:07Z）建好。Checked: 2026-12-19 `list_issues` 讀 project 最近六張（`GAR-101` 12-14 16:07Z 建、到期 12-21，`createdBy` 是空的）。recurring 本身的設定沒讀到（Linear MCP 沒有讀它的工具、`list_templates` 回空），仍是推論。
- 非論壇的 FFXIV 來源（現在只開 Lodestone）往回看 7 天，跨週靠標題指紋不再分析；論壇項目不走標題指紋，靠窗口首尾相接。Checked: `src/collector.py:35-36`、`:341`（`html_patch` 用 7 天的 `CUTOFF`，不吃 `lookback_days`）；`src/filter.py:199-204`（帶 `dedup_key` 的略過指紋）；`src/collector.py:583-587`（窗口以週一為界）；`src/main.py:79-89`（收集到分析之間沒有已存連結的略過）。12-14 的 FFXIV 候選 99 篇全是論壇（run `49293079948`）。
- Linear recurring 拆成兩個要在網頁上設，由維護者操作。Checked: Linear MCP 的工具沒有建或改 recurring 的（2026-12-19 查 `list_templates`、`get_issue` 的欄位）。能不能拆成兩個、各自產生一張 issue 仍 Unchecked：沒設過；不能的話驗收照現行「0 張就補建」的規則自己建，報告第一行標出。
- 驗收照現行的權限與輸出規則跑（repo 唯讀、對外只寫 Linear、讀不到 log 就寫無法驗證）。Checked: `routines/weekly-verify/PROMPT.md:7-18`。
- `GNS-20261124-fcg` 之後 FFXIV 週報改成熱點分析，耗時與驗收內容會變，這次排的日期到時可能再調。Unchecked: fcg 還沒開 spec；若到時日期不合，再開一列改，不在本 spec。
- FFXIV 站照週次讀資料庫，同一個 ISO 週的文章合成一批；發布端寫的靜態檔（`{week_id}.json`、`.html`）同週會被覆寫，但站台不讀它們。Checked: `src/publisher.py:32-34`（週次取執行當天的 ISO 週）、`:53-83`（同週覆寫檔、`index.json` 只留一筆）；`pages/shared/app.js:473`、`:515`（站台讀 `/api/weeks`）。
- 術語收錄（`auto-kb.yml`）由 FFXIV 週報跑完觸發，跟著改期，不必另改排程。Checked: `.github/workflows/auto-kb.yml:4-6`（`workflow_run`，只認「Garyu News Scraper 週報（FFXIV）」）。
- daily 的排程不在範圍內。Checked: BACKLOG `GNS-20261204-cwk` 的完成條件只列兩支週報、驗收 routine、FOCUS 與 Linear recurring。
