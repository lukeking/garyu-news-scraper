# Quickstart：怎麼驗、怎麼切換

M＝切換週的週一（research R5）。切換週在片 1、片 2 都 merge 之後由維護者選，最早 2027-01-04。
M＝2027-01-04（已定 2026-12-20，片 2 `#275` merge 之後）：M−4＝2026-12-31（週四），M+4＝2027-01-08（週五），M+5＝2027-01-09（週六）。

## 片 1：論壇窗口（程式）

```bash
.venv/bin/python -m pytest tests/unit/test_vb_forum_window.py tests/unit/test_workflow_parity.py -q
.venv/bin/python -m pytest tests/unit -q
```

- 現有的窗口測試不改就要照過（兩個設定都沒設＝現行）。
- 新加的案例照 `contracts/forum-window.md` 的表：切換週週一、週五、下一個週五、週五之前手動觸發（空窗口）、排程時刻本身；不合法的值讓收集前失敗；兩句 log 的字句。
- merge 之後 prod 行為不變：三支 workflow 都還沒設這兩個變數。

## 片 2：驗收與提醒的新檔（規則文字）

- `VERIFY.md`、`CHECKS.md`、`REMIND.md`、`FOCUS-traffic.md`、`FOCUS-ffxiv.md` 新增；`PROMPT.md`、`FOCUS.md`、`FOCUS-CHECK.md` 不動（live 的 routine 還在讀）。
- `.github/cold-review-paths` 加上 `VERIFY.md`、`CHECKS.md`、`REMIND.md`；`README.md` 寫「切換中」的說明（新舊檔各給誰讀）。
- 驗收：逐條對 FR-004～FR-009、FR-013 與 `contracts/verify-routine.md` 審文字；動到 `README.md`，要 cold review。
- `CHECKS.md` 的每一節都要對得回現在 `PROMPT.md` 常設檢查或 `FOCUS.md` 的某一節（搬，不新增判斷）；對不回的列在 PR 內文。

## 片 3：切換（排程與串接）

照順序做；每一步先寫出「新排程第一次觸發的時間」與「那一刻認定的本期」（research R5 那張表），再動手（FR-010）。

1. 週一 M−7 04:00Z 那次舊提醒跑完之後、週一 M 04:00Z 之前，經維護者核可後改 `trig_01FZbTNiS7Sh4db8FucgSPsd`：開場 prompt 換成交通提醒那段。
2. 週四 M−4 07:00Z 那次舊驗收跑完（RemoteTrigger `list_runs` 看到它結束）之後，經維護者核可後（各支的時段照 research R5，已定 2026-12-22）：
   - 週二 M+1 07:00Z 之前改 `trig_01CwfWU47Bh7w5r8NFKGQCED`：cron `0 7 * * 2`、開場 prompt 換成交通驗收那段；
   - 週五 M−3 04:00Z 之後、週五 M+4 04:00Z 之前建 FFXIV 提醒（cron `0 4 * * 5`）；
   - 週六 M−2 07:00Z 之後、週六 M+5 07:00Z 之前建 FFXIV 驗收（cron `0 7 * * 6`）。
   四支都用 `get` 讀回 cron、開場 prompt、connector、`next_run_at`。FFXIV 兩支要在第 5 步的 PR 轉 ready 之前建好（README 要寫讀回的值）。
   以 M＝2027-01-04：第 1 步在 12-28 下午到 12-30，第 2 步在 01-04 到 01-05 15:00（台北）。
3. 維護者在 Linear 網頁上：交通的 recurring 改標題「週報驗收（交通）」，FFXIV 新建一個（到期週五、標題「週報驗收（FFXIV）」）。
   做不到的話照記，驗收會自己建、在報告第一行標出。這一步不必等第 2 步：FFXIV 的在週五 M+4 之前建好（第一張到期週五 M+4，research R5），
   交通的改名早晚都不影響認領。
4. 週二 M+1 07:00Z 之前 merge `FOCUS-traffic.md` 滾到 M；週六 M+5 07:00Z 之前 merge `FOCUS-ffxiv.md` 滾到 M+4，加上「本週另驗週一 M 那一次 FFXIV 週報（run ID 寫進去）」。
5. 週一 M 的 FFXIV 週報起跑之後（`gh run list --workflow weekly-ffxiv.yml` 看到它）、週五 M+4 00:00Z 之前 merge 切換的 PR：
   - `weekly-ffxiv.yml` cron `0 0 * * 5`；
   - 三支 workflow 週報程式那一步加 `FFXIV_FORUM_WINDOW_WEEKDAY: "4"`、`FFXIV_FORUM_WINDOW_START: "<M>"`；
   - `pages/ffxiv/index.html` 頁尾「每週一更新」→「每週更新」；
   - 刪 `PROMPT.md`、`FOCUS.md`、`FOCUS-CHECK.md`，`.github/cold-review-paths` 跟著改；
   - `README.md` 的 routine 設定照第 1、2 步讀回的值寫；
   - 移出 BACKLOG `GNS-20261204-cwk`，用 `backlog.py add` 開讀回那一列（`due:` 週六 M+12 之後）。
6. merge 之後、週五 M+4 之前，手動觸發 `weekly-dry-run.yml`（`category` = `ffxiv`、`level` = `dry-input`）一次：
   log 有 `論壇窗口是空的：起點下限 <M> 不早於終點 <M−3>，這次不收論壇` 就表示設定接上了（週五之前觸發，窗口照設計是空的）。

## 片 4：讀回（等真的 run）

讀這些 run，每一條寫進讀回那一列指到的地方（spec 的 SC）：

| SC | 讀什麼 |
|---|---|
| SC-001 | `gh run list` 兩支週報 M、M+7（交通）與 M+4、M+11（FFXIV）的 `event` 都是 `schedule`、`createdAt` 的星期幾 |
| SC-002 | Linear 那四張 issue（交通 M、M+7，FFXIV M+4、M+11）在週二／週六寫進、讀回完整；另一支那張沒被改到（`updatedAt` 與內容） |
| SC-003 | 論壇：週一 M 與週五 M+4 兩次 FFXIV 的 `論壇窗口：` 那一行首尾相接（同一串在兩個窗口都有回覆時標題會出現兩次，那是兩段不同的回覆，不算重複）。Lodestone：週五那次 `✓ 分析完成：` 的 Lodestone 標題沒有一則出現在週一那次，重疊的 3 天在週五印 `跨週去重跳過` |
| SC-004 | 交通 M 那次只被週二 M+1 驗；FFXIV M 與 M+4 兩次都在週六 M+5 那份報告裡；週四 M+3 沒有任何驗收 run（RemoteTrigger `list_runs`） |
| SC-005 | 週一 M、週五 M+4 兩次提醒的 run 結果：過期的推播＋日曆、已更新的只留一行 |
