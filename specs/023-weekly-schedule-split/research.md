# Research: 週報錯開與驗收拆分

spec：`specs/023-weekly-schedule-split/spec.md`。讀數沒有另外標日期的都是 2026-12-19 讀的（R1、R5、R9 有 2026-12-22 的讀數，各自標了）；「提案」是 plan 的選擇，還沒有人定過。

## R1 兩支 routine 的現況（實測）

- 驗收：`trig_01CwfWU47Bh7w5r8NFKGQCED`，cron `0 7 * * 4`，model `claude-sonnet-5`，tools `Bash`、`Read`、`Grep`、`Glob`，connector 只有 Linear；
  開場 prompt 指向 `routines/weekly-verify/PROMPT.md`，讀不到時的退路寫死「`dueDate` 等於本週一」。下一次 12-24 07:00Z，上一次 12-17 成功。
- 過期提醒：`trig_01FZbTNiS7Sh4db8FucgSPsd`，cron `0 4 * * 1`，model `claude-sonnet-5-5`，tools 多 `ToolSearch`、`PushNotification`，connector 只有 Google Calendar；
  開場 prompt 指向 `FOCUS-CHECK.md`，讀不到時的推播文字還寫「週三」。下一次 12-21 04:08Z。
- 兩支都在執行時從 `main` 讀 repo 的檔：改那幾個檔就是改 live 的 routine（`README.md`「改它們＝改 routine 的行為」）。
- **Decision（已定 2026-12-22）**：保留兩個 trigger，改成交通那一支（驗收改 cron `0 7 * * 2`、提醒維持 `0 4 * * 1`，兩支都換開場 prompt）；
  FFXIV 各新建一支（驗收 `0 7 * * 6`、提醒 `0 4 * * 5`），model、tools、connector 照交通那一支抄。改與建照 R5 的逐支時段做，做之前問、做完用 `get` 讀回（FR-011）。
- 2026-12-22 用 `get` 讀回：兩支的 model 都是 `claude-sonnet-5-6`，`updated_at` 是 2026-12-22 05:00Z（上面 12-19 讀到的是 `claude-sonnet-5`、`claude-sonnet-5-5`；誰改的沒有查到）。
  新建的兩支照建的那一刻讀回的值抄。
- **Alternatives**：四支都新建、舊的停用——run 紀錄斷在舊 ID，README 的 ID 全換；沒有換來什麼。

## R2 Linear recurring（部分實測）

- project 最近六張：recurring 產生的 issue 標題「週報驗收」、`dueDate` 是週一，提早一週在週一約 16:07Z 建好，`createdBy` 是空的
  （`GAR-101`：12-14 16:07Z 建、到期 12-21）。
- recurring 本身的設定讀不到：Linear MCP 沒有讀或改 recurring 的工具，`list_templates`（team Garyu）回空。
- **Decision（兩張 issue 與標題已定 2026-12-19；舊標題由交通驗收認領已定 2026-12-22）**：交通那個 recurring 改標題「週報驗收（交通）」，FFXIV 新建一個（標題「週報驗收（FFXIV）」、到期週五、同樣提早一週），
  由維護者在網頁上設。驗收找 issue 的規則容得下沒改名的舊標題與自己寫過的標題（`contracts/verify-routine.md`「找 issue」），
  recurring 沒設好時照現行「0 張就補建」自己建、報告第一行標出——所以 recurring 晚設不會讓驗收失敗，只會多一行標記。
- 已經產生、標題還是「週報驗收」的 issue（`GAR-101` 到期 12-21，之後每週一張）在切換前都由舊 routine 照舊處理；
  切換週那一張（到期 M）若還是舊標題，交通驗收照「找 issue」的舊標題那一條認領。

## R3 論壇窗口（實測；處理方式已定 2026-12-19）

- 窗口＝［執行那一週的週一 00:00 UTC − 7 天, 該週一 00:00 UTC）（`src/collector.py:583-587`，spec 015 R1；`tests/unit/test_vb_forum_window.py:17-24`：同一週的週三重跑拿到同一個窗口）。
- 論壇項目帶 `dedup_key`，跨週不走標題指紋（`src/filter.py:199-204`）；收集到分析之間沒有「連結已存在就略過」（`src/main.py:79-89`）。
- 12-14 那次（run `49293079948`）FFXIV 候選 99 篇、入選 60 篇全是論壇；42 個論壇版有 1 個印了「回滿 15 串」截斷警告（EN 綜合版，第 15 串的最後回覆是 12-13 19:23Z，
  run 在 13:06Z 起跑），翻頁上限 1 次。RSS 只取 15 串（`_VB_RSS_LIMIT`，`:573`），串要「最後回覆 ≥ 窗口起點」才收（`:720`），回覆從最新一頁往前翻、最多 `max_pages` 頁（`:669-673`）。
- 窗口不改時，週五跑：同一個 ISO 週的週一與週五拿到同一個窗口、同樣的連結，週五那次把整批論壇再分析一次；平常週窗口在 run 之前 4 天就關了，
  內容晚 4 天發，忙的版在 RSS 與翻頁上限裡被週一到週四的新回覆擠掉（被擠掉多少沒量過）。
- **Decision（已定 2026-12-19）**：窗口改以 FFXIV 週報排程的那一天為界，加一個起點下限（spec FR-014）。
- **Decision（提案，做法）**：
  - 窗口＝［max(終點 − 7 天, 下限), 終點），終點＝現在或之前最近的「排程那一天」00:00 UTC。起點 ≥ 終點時窗口是空的：印原因、不收論壇。
  - 兩個設定放在週報程式那一步的 env：`FFXIV_FORUM_WINDOW_WEEKDAY`（0＝週一……6＝週日，沒設＝0）、`FFXIV_FORUM_WINDOW_START`（`YYYY-MM-DD`，沒設＝沒有下限）。
    跟 cron 寫在同一個 workflow 檔，切換的 PR 一次改齊；`tests/unit/test_workflow_parity.py` 要求三支 workflow 的程式步驟 env 相同，所以三支都加。
  - 值不合法（不是 0～6、日期解析不出）時收集之前就讓 run 失敗、印出哪個變數與它的值（憲章 I：不能靜靜失效）。
  - 每次 run 印一行用的窗口（`contracts/forum-window.md`），SC-003 的讀回靠這一行。
- **Alternatives**：(a) 查資料庫拿每串上次分析到的回覆 id（spec 015 R1 的 (b)）——最嚴格，但多一個查詢與它的失敗路徑，也改了同週重跑的行為；
  (b) 設定放 `PIPELINE_CONFIG_YML` 的 `ffxiv` 區塊——它是 prod 變數，切換時要另外核可改 prod，又跟 cron 分在兩處；
  (c) 從 `github.event.schedule` 推排程日——手動觸發時沒有這個值。

## R4 非論壇來源（實測）

- FFXIV 只開兩類來源：42 個論壇版與 1 個 Lodestone（`config/sources_ffxiv.example.yml`；另一個 `html_patch` 停用）。
- Lodestone 往回看固定 7 天（`CUTOFF`，`src/collector.py:35-36`、`:341`；`html_patch` 不吃 `lookback_days`），跨週靠標題指紋不再分析。
- 切換週週一、週五兩次的 7 天重疊 3 天，重疊的靠標題指紋擋；不缺：週五那次往回看到週一前 3 天。之後週五接週五，7 天首尾相接（排程延遲造成的重疊或縫跟現在一樣）。
- **Decision**：不改。

## R5 切換週與「本期」（FR-010；逐支時段已定 2026-12-22）

M＝切換週的週一。切換週在切換前的片都 merge 之後由維護者選，最早 2027-01-04（前一週 12-28 照舊排程，FOCUS 照舊在 12-31 07:00Z 前滾）。

| 改什麼 | 改的時段 | 新排程第一次觸發 | 那一刻認定的本期 | 舊排程處理過嗎 |
|---|---|---|---|---|
| 交通驗收 cron 週四 → 週二 | 週四 M−4 07:00Z 那次跑完之後、週二 M+1 07:00Z 之前 | 週二 M+1 07:00Z | 週一 M 的交通週報、M−6～M−1 的 daily | 沒有：週四 M−4 驗的是 M−7 那一期 |
| FFXIV 驗收（新建） | 週六 M−2 07:00Z 之後、週六 M+5 07:00Z 之前 | 週六 M+5 07:00Z | 週五 M+4 的 FFXIV 週報，加週一 M 那一次（`FOCUS-ffxiv.md` 當週的一次性項目） | 沒有：週一 M 那次沒有舊的驗收會驗 |
| 交通提醒改開場 prompt | 週一 M−7 04:00Z 那次跑完之後、週一 M 04:00Z 之前 | 週一 M 04:00Z | `FOCUS-traffic.md` 適用週 M | 沒有：週一 M−7 那次檢查的是 `FOCUS.md` |
| FFXIV 提醒（新建） | 週五 M−3 04:00Z 之後、週五 M+4 04:00Z 之前 | 週五 M+4 04:00Z | `FOCUS-ffxiv.md` 適用週 M+4 | 沒有 |
| FFXIV 週報 cron 週一 → 週五、窗口設定 | 週一 M 的 FFXIV run 起跑之後（`gh run list` 看到它）、週五 M+4 00:00Z 之前 | 週五 M+4 00:00Z | 論壇窗口［M, M+4）；站上批次是 M 所在的 ISO 週（跟週一那批合成一批） | 沒有：週一 M 那次收的是［M−7, M） |
| FFXIV recurring（新建） | 週五 M+4 之前（照交通那個提早一週建的形狀推論，要在週五 M−3 前設好才會提早建；沒量過） | 到期週五 M+4 的那一張 | 週五 M+4 | 沒有；沒設好時驗收自己建 |

- 四支 routine 各排各的時段（已定 2026-12-22；原本寫成同一個時段「週四 M−4 那次跑完之後、週一 M 之前」）。上限是新排程第一次要跑的那一刻，下限是舊排程最後一次跑完；
  時段從 cron 推出，2026-12-22 讀回兩支現有 routine 的 cron 與 `next_run_at`（12-24 07:00Z、12-28 04:08Z）相符。
- FFXIV 兩支有下限：太早建，週五 M−3 的提醒會報過期（`FOCUS-ffxiv.md` 的適用週還沒滾），週六 M−2 的驗收會去驗不存在的週五週報、補建一張 issue。
  下限寫的是 cron 的時刻，平台實際起跑會晚幾分鐘（交通提醒 12-28 的 `next_run_at` 是 04:08Z）：建在下限之後留一點時間，建完讀回 `next_run_at`，確認第一次是預期的那一天。
- FFXIV 兩支的上限是它們自己第一次要跑的那一刻，但切換的 PR 要寫四支讀回的值（tasks T012 的 README），所以實際上要在那個 PR 轉 ready 之前建好：
  它在週五 M+4 00:00Z 之前 merge，還要留 cold review 的時間。M＝2027-01-04 排在 01-04 到 01-05，離 01-08 00:00Z 兩天多。
- 分開排的原因：改與建在本機 session 用 RemoteTrigger 做（雲端 session 內不能用 `/schedule` 是 2026-09-15 量的，之後沒有重量），週四 M−4 到週一 M 之間不保證有本機 session。
- 交通驗收錯過週二 M+1 07:00Z 時：那個週二不會跑。補救是發現就改，改完手動 Run now 一次（`VERIFY.md` 的本期是今天或之前最近的週一，下一個週一之前跑都還是 M）。
  到週四 M+3 07:00Z 還沒改，舊 cron 會照舊的開場 prompt 再跑一次：切換的 PR 已經 merge 的話 `PROMPT.md` 已刪，那次走舊 prompt 的退路，
  把到期週一 M 那張的標題改成「routine 讀不到 PROMPT.md」；還沒 merge 的話它照舊檔連 FFXIV M 一起驗，週六 M+5 會再驗一次。
- 週報的 cron 要等週一 M 那次真的起跑才 merge：GitHub 的排程常晚 4.5～13 小時（spec Assumptions），還沒起跑就換成週五，週一那次可能不跑。
- 三次週報各驗一次（FR-013）：交通 M 由週二 M+1 驗；FFXIV M 與 M+4 由週六 M+5 驗（同一張 issue、同一份報告分兩節）；週四 M−4 是舊 routine 最後一次，驗的是 M−7 那一期。
- 以 M＝2027-01-04 為例：週一 12-28 04:00Z 舊提醒最後一次，之後到 12-30 改交通提醒；週四 12-31 舊驗收最後一次；01-04 到 01-05 07:00Z 之間改交通驗收、建 FFXIV 兩支
  （要本機的兩段排在 12-28 下午到 12-30、01-04 到 01-05 15:00 台北，已定 2026-12-22）；01-04 FFXIV 起跑後 merge cron；01-05 交通驗收；01-08 FFXIV 週報（窗口［01-04, 01-08））；
  01-09 FFXIV 驗收（驗 01-04 與 01-08）；第二週的 FFXIV 驗收在 01-16。

## R6 routine 的檔案怎麼放（提案）

- 現在的 `PROMPT.md`、`FOCUS.md`、`FOCUS-CHECK.md` 在切換前都還被 live 的 routine 讀，原地改就會在 merge 那一刻改掉週四那次的行為。
- **Decision（提案）**：新檔用新名字，切換前就 merge；routine 的開場 prompt 在切換時換過去；舊的三個檔在切換那個 PR 刪掉。

| 檔 | 內容 | 讀者 | cold review |
|---|---|---|---|
| `VERIFY.md` | 權限、INTEGRITY、ENVIRONMENT、日期、找 run、輸出；交通、FFXIV 各一節寫自己那一支的日期與 run | 兩支驗收 | 要（加進 `.github/cold-review-paths`） |
| `CHECKS.md` | FOCUS 固定：常設檢查的判斷（現在 `PROMPT.md` 的 (A)(B) 與 `FOCUS.md` 各節的判斷），每節標交通或 FFXIV | 兩支驗收 | 要 |
| `FOCUS-traffic.md`、`FOCUS-ffxiv.md` | FOCUS 變動：適用週、比較基準、L1 前兩週（交通）、還沒讀回的項目、當週的一次性項目 | 各自那一支驗收、各自那一支提醒 | 不要（跟現在的 `FOCUS.md` 一樣每週滾） |
| `REMIND.md` | 過期提醒：開場 prompt 說是哪一支，只看那一份變動檔 | 兩支提醒 | 要 |
| `README.md` | 四支 routine 的設定（重建用）、每週維護、怎麼知道它沒跑 | 人 | 已經是 |

- 開場 prompt 只帶「讀哪個檔、驗哪一支」，其餘都在檔裡（現行做法）。四段開場 prompt 的全文在 `contracts/verify-routine.md`。
- **Alternatives**：(a) 兩份完整的 prompt——權限、INTEGRITY、輸出各寫兩次，會漂；(b) 原地改——切換前 merge 就改到 live 的週四；
  (c) 固定的判斷併進 `VERIFY.md`——已定把 FOCUS 拆成固定與變動兩類檔（2026-12-19），而且常設判斷與流程分開，檢討判斷時不必動流程。

## R7 偵測沒跑（FR-006）

- 現在是「週四晚上本週 issue 還停在 Todo」（`README.md`「怎麼知道它沒跑」），沒有會自己響的提醒；routine 寫不進 Linear 時自己推播（`PROMPT.md`「輸出」第 3 步）。
- **Decision（提案）**：照現行做法拆成兩個時點：交通週二晚上、FFXIV 週六晚上看自己那張 issue。不加新的提醒 routine：不在本 spec 的完成條件裡；
  若要加，另開一列。

## R8 FOCUS 期限（FR-012）

- 切換前一週（M−7）照舊排程：`FOCUS.md` 在週四 M−4 07:00Z 前滾。切換週：`FOCUS-traffic.md` 在週二 M+1 07:00Z 前、`FOCUS-ffxiv.md` 在週六 M+5 07:00Z 前滾到切換週，
  `FOCUS-ffxiv.md` 帶週一 M 那一次的一次性項目。切換那個 session 照 handoff 的期限程序問提醒。

## R9 Linear connector 的工具改名（實測 2026-12-22）

- 12-17 的驗收 run（`cse_017WJgkicBuNra8z2APTL87Y`）log 裡呼叫的是 `mcp__Linear__list_issues`、`mcp__Linear__save_issue`。
- 2026-12-22 同一個 connector（`https://mcp.linear.app/mcp`）在本機 session 只有 `ListIssues`、`UpdateIssue`、`CreateIssue`、`RetrieveEntities`、`SearchEntities` 這一類名字，舊名一個都沒有；
  列 issue 要給 project 的 id，不是名字。
- 2026-12-22 12:02Z 手動跑 `trig_01CwfWU47Bh7w5r8NFKGQCED` 一次（`cse_017WJgkkb6UjLY7WnZBT5zPg`，開場 prompt 與 `PROMPT.md` 都沒改）：`ToolSearch` 選了新名，
  呼叫 `SearchEntities`（找 project）、`ListIssues`、`UpdateIssue`，舊名沒有被呼叫；`result: success is_error=false turns=19 duration=128s`；
  `GAR-101` 轉 In Review，project 的 issue 數前後都是 23（沒有補建）。
- 12-17 那次從建立到最後一個事件約 8 分半，這次 128 秒；報告有沒有少做沒有對過。
- **Decision（已定 2026-12-22）**：`PROMPT.md` 不動（只剩 12-24、12-31 兩次，切換時刪）。`VERIFY.md` 的「找 issue」「寫入」與開場 prompt 的退路改成寫要做的事
  （列出 project 的 issue、不用模糊搜尋判斷存在；一次寫入標題、內文、狀態），現行工具名只當例子；另一個 PR、cold review，週二 M+1 07:00Z 之前 merge（tasks T019）。
- **Alternatives**：照新名改寫——connector 再改名一次，字句又過期，而且這次量到模型自己換得過去。
