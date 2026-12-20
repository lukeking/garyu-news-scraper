# 週報驗收 routine

每週四 07:00Z（台北 15:00）由 cloud routine 驗收同一週週一的兩份週報（交通、FFXIV）與前六天的 daily，報告寫進 Linear project
「News Scraper Weekly Verification」的本週 issue（`dueDate` 是那個週一）。
2026-11-24 從週一 07:00Z 改到週四（已定 2026-11-24，`GNS-20261123-1wx`）：FFXIV 那一支週報的上限調到 60 篇之後，估計跑到 07:00Z 之後才結束。

| 檔案 | 讀者 | 內容 |
|---|---|---|
| `PROMPT.md` | routine | 常設指示：找 run、INTEGRITY、常設檢查、寫進 Linear |
| `FOCUS.md` | routine | 本週重點：要追的 issue 與比較基準，每週更新 |
| `FOCUS-CHECK.md` | 週一 routine | FOCUS 過期時推播＋建日曆事件提醒（每週一 04:00Z） |
| `VERIFY.md` | 切換後的兩支驗收 | 流程：權限、INTEGRITY、本期、找 run、找 issue、輸出；「交通」「FFXIV」各一節 |
| `CHECKS.md` | 切換後的兩支驗收 | 常設檢查的判斷，每節標交通或 FFXIV |
| `FOCUS-traffic.md` | 切換後的交通驗收與提醒 | 交通每週的數字：適用週、基準、L1 前兩週、對照、還沒讀回的項目 |
| `FOCUS-ffxiv.md` | 切換後的 FFXIV 驗收與提醒 | FFXIV 每週的數字：適用週、基準、當週的一次性項目、對照、還沒讀回的項目 |
| `REMIND.md` | 切換後的兩支提醒 | FOCUS 變動檔過期時推播＋建日曆事件（交通週一、FFXIV 週五 04:00Z） |
| `README.md` | 人 | 本檔：routine 怎麼接、怎麼維護 |

routine 在執行時從 `main` 讀 `PROMPT.md` 與 `FOCUS.md`——**改它們＝改 routine 的行為，走 PR，且要在週四 07:00Z 前 merge。**

### 切換中（spec 023）

`VERIFY.md`、`CHECKS.md`、`FOCUS-traffic.md`、`FOCUS-ffxiv.md`、`REMIND.md` 已經在 `main`，但還沒有 routine 讀：
切換之前，週四的驗收照舊讀 `PROMPT.md` 與 `FOCUS.md`，週一的提醒照舊讀 `FOCUS-CHECK.md`，每週維護照舊滾 `FOCUS.md`。
新檔在切換時才接上（四支 routine 的開場 prompt 改指新檔），步驟見 `specs/023-weekly-schedule-split/quickstart.md` 的片 3；
切換時先把這段期間舊三檔的改動帶進新檔（`specs/023-weekly-schedule-split/tasks.md` T015），舊三檔在切換之後刪掉。

## 每週維護

讀完本週報告、把 issue 移 Done 之前，更新 `FOCUS.md`：改「適用週」、換比較基準、把「L1 前兩週」往前滾一週（刪最舊、補本週）、增刪要追的項目。
`FOCUS.md` 裡還沒讀回的讀回項目，每次滾都帶到新的一版，讀回完成才拿掉（憲章「Layered Acceptance」）。
沒更新不會漏跑：routine 照舊版做，並在報告第一行標出 `FOCUS.md` 過期。

## 怎麼知道它沒跑

**週四晚上本週 issue 還停在 Todo ＝ routine 沒跑完。** routine 沒有自動重試，失敗也不保證會通知；
補救只有到 routine 頁面手動 Run now。

## routine 設定（重建用）

- ID：`trig_01CwfWU47Bh7w5r8NFKGQCED`
- cron：`0 7 * * 4`（UTC；2026-11-24 前是 `0 7 * * 1`）
- model：`claude-sonnet-5`；tools：`Bash`、`Read`、`Grep`、`Glob`
- connector：Linear（只有這一個）
- repo：`lukeking/garyu-news-scraper`
- 開場 prompt（routine 物件裡只有這段，其餘都在 `PROMPT.md`）：

```text
你是 cloud routine，零先前脈絡。讀 repo 的 `routines/weekly-verify/PROMPT.md`，完整照做（它會叫你讀同目錄的 `FOCUS.md`）。

讀不到 PROMPT.md 時不要自己猜任務，只做這件事就停：用 Linear `list_issues`（`project` = `News Scraper Weekly Verification`，不要帶 `query`）找 `dueDate` 等於本週一（今天或之前最近的週一，UTC，用 `date -u` 算）、`statusType` 不是 `duplicate` 或 `canceled` 的 issue，用 `save_issue` 把 `title` 改成 `[驗收] MM-DD 週報 — ⚠️ routine 讀不到 PROMPT.md`、`state` 改成 `In Review`，`description` 寫上 `ls routines/weekly-verify` 與 `git log -1 --format='%h %cI'` 的輸出。找不到 issue 就在最後一則訊息說明。
```
