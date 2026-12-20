# Data Model: 週報錯開與驗收拆分

沒有資料表的改動。下面是這個 spec 會動到的東西各自有什麼欄位、誰寫誰讀。

## 論壇窗口（FR-014；`contracts/forum-window.md`）

- 欄位：排程那一天（0～6）、起點下限（日期或無）、起點、終點（UTC）。
- 由「現在」與兩個設定算出，不存；每次 run 印一行。
- 狀態：一般（7 天）、切換週週五（從下限開始，4 天）、空的（下限不早於終點）。

## 週報 run（GitHub Actions）

- 欄位：workflow（`weekly-traffic.yml`／`weekly-ffxiv.yml`）、`event`（`schedule`／`workflow_dispatch`）、`createdAt`、job 起訖、`conclusion`。
- 排程：交通 `0 0 * * 1`（不變）；FFXIV `0 0 * * 1` → `0 0 * * 5`。

## 驗收 routine 與過期提醒（cloud trigger；`contracts/verify-routine.md`）

- 欄位：trigger ID、cron、model、tools、connector、開場 prompt、`next_run_at`、上一次 run 的狀態。
- 四支：交通驗收、FFXIV 驗收、交通提醒、FFXIV 提醒。開場 prompt 指定讀哪個檔、哪一支。

## 驗收報告（Linear issue）

- 欄位：identifier、project（「News Scraper Weekly Verification」）、`dueDate`（本期：交通週一、FFXIV 週五）、標題、`statusType`、description（報告）。
- 生命週期：recurring 提早建好（Todo，標題「週報驗收（<類別>）」）→ 驗收寫入（In Review，標題 `[驗收] MM-DD 交通週報 — …` 或 `[驗收] MM-DD FFXIV 週報 — …`）→ 維護者讀完移 Done。
  沒有 recurring 產生的那張時，驗收自己建再寫。
- 識別：project ＋ `dueDate` ＋ 標題（`contracts/verify-routine.md`「找 issue」）。

## FOCUS 檔（`routines/weekly-verify/`）

- 固定檔 `CHECKS.md`：常設檢查的判斷，每節標交通或 FFXIV。久久改一次，走 cold review。
- 變動檔 `FOCUS-traffic.md`、`FOCUS-ffxiv.md`：
  - `適用週：YYYY-MM-DD`（交通是週一、FFXIV 是週五）：提醒與驗收都靠這一行判斷有沒有過期。
  - 比較基準的數字、L1 前兩週（只有交通）、還沒讀回的項目（憲章 Layered Acceptance）、當週的一次性項目（切換週 FFXIV 那份點名週一那一次）。
  - 每週由維護者滾一次，在各自的驗收之前 merge。
