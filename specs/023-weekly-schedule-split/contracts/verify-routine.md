# 契約：驗收與過期提醒的 routine（FR-004～FR-009、FR-011、FR-013）

已定（2026-12-19）：交通驗收週二 07:00Z、FFXIV 驗收週六 07:00Z；各一張 issue，標題「週報驗收（交通）」「週報驗收（FFXIV）」，到期日是各自週報那天；
過期提醒在各自週報那天 04:00Z。檔名（research R6）已隨片 2 進 `main`。
已定（2026-12-22）：兩支改、兩支建（research R1），各支的時段照 research R5；開場 prompt 的骨架照下面兩段；舊標題「週報驗收」由交通驗收認領（research R2）。
開場 prompt 的退路與 `VERIFY.md` 裡 Linear 的操作要改成寫要做的事、現行工具名只當例子（research R9，tasks T019）；下面的 `list_issues`、`save_issue` 到那個 PR 才改。

## 四支 trigger

| 用途 | trigger | cron | connector | 開場 prompt 指向 |
|---|---|---|---|---|
| 交通驗收 | `trig_01CwfWU47Bh7w5r8NFKGQCED`（改） | `0 7 * * 2` | Linear | `VERIFY.md` 的「交通」 |
| FFXIV 驗收 | 新建 | `0 7 * * 6` | Linear | `VERIFY.md` 的「FFXIV」 |
| 交通提醒 | `trig_01FZbTNiS7Sh4db8FucgSPsd`（改） | `0 4 * * 1`（不變） | Google Calendar | `REMIND.md` 的「交通」 |
| FFXIV 提醒 | 新建 | `0 4 * * 5` | Google Calendar | `REMIND.md` 的「FFXIV」 |

新建的兩支照改的那一支抄 model、tools、repo、environment。改完與建完都用 RemoteTrigger `get` 讀回 cron、開場 prompt、connector 與 `next_run_at`，
README「routine 設定（重建用）」照讀回的值寫（FR-011）。

## 開場 prompt（`<類別>` 是 `交通` 或 `FFXIV`，`<本期>` 是 `本週一` 或 `本週五`）

驗收：

```text
你是 cloud routine，零先前脈絡。讀 repo 的 `routines/weekly-verify/VERIFY.md`，照「<類別>」那一支完整照做（它會叫你讀同目錄的 `CHECKS.md` 與 `FOCUS-<traffic 或 ffxiv>.md`）。

讀不到 VERIFY.md 時不要自己猜任務，只做這件事就停：用 Linear `list_issues`（`project` = `News Scraper Weekly Verification`，不要帶 `query`）找 `dueDate` 等於<本期>（今天或之前最近的週<一或五>，UTC，用 `date -u` 算）、`statusType` 不是 `duplicate` 或 `canceled` 的 issue，照 VERIFY.md 的「找 issue」挑出<類別>那一張（讀不到就挑標題含「<類別>」的；交通也收標題剛好是「週報驗收」的），用 `save_issue` 把 `title` 改成 `[驗收] MM-DD <交通週報 或 FFXIV 週報> — ⚠️ routine 讀不到 VERIFY.md`（開頭跟「找 issue」認領的一字不差）、`state` 改成 `In Review`，`description` 寫上 `ls routines/weekly-verify` 與 `git log -1 --format='%h %cI'` 的輸出。找不到 issue 就在最後一則訊息說明。
```

提醒：

```text
你是 cloud routine，零先前脈絡。讀 repo 的 `routines/weekly-verify/REMIND.md`，照「<類別>」那一支完整照做。

讀不到那個檔時不要自己猜任務，只做這件事就停：用 `ToolSearch` 載入 `PushNotification`，呼叫一次，`status` = `proactive`，`message` = 「garyu <類別> FOCUS 檢查讀不到 REMIND.md，FOCUS-<traffic 或 ffxiv>.md 是否過期未知」。最後一則訊息附上 `ls routines/weekly-verify` 與 `git log -1 --format='%h %cI'` 的輸出。
```

## 本期

| 類別 | 本期 | 要驗的 run | 驗收時點 |
|---|---|---|---|
| 交通 | 今天或之前最近的週一 | 本期那天的「週報（交通）」、本期前六天（週二到週日）的 daily | 週二 07:00Z |
| FFXIV | 今天或之前最近的週五 | 本期那天的「週報（FFXIV）」；`FOCUS-ffxiv.md` 當週的一次性項目點名的其他 run（切換週的週一那一次） | 週六 07:00Z |

報告裡的 MM-DD 與 issue 的到期日都指本期。

## 找 issue（`VERIFY.md`「輸出」）

Linear `list_issues`，`project` = `News Scraper Weekly Verification`，不帶 `query`；留下 `dueDate` 等於本期、`statusType` 不是 `duplicate` 或 `canceled`、而且標題符合下表的：

| 類別 | 認領的標題 |
|---|---|
| 交通 | 剛好是「週報驗收（交通）」或「週報驗收」（recurring 改名之前產生的）；或以「[驗收] MM-DD 交通週報」開頭（同一期重跑） |
| FFXIV | 剛好是「週報驗收（FFXIV）」；或以「[驗收] MM-DD FFXIV 週報」開頭（同一期重跑） |

- 1 張 → 用它。0 張 → 用 `save_issue` 建一張（`team` = `Garyu`、project 同上、`dueDate` = 本期、`title` = 「週報驗收（<類別>）」），報告第一行寫 `⚠️ 本期 issue 不是 recurring 產生的，由 routine 補建`。
  2 張以上 → 用 identifier 數字最小的那張，報告第一行列出其他幾張。
- 交通的到期日都是週一、FFXIV 都是週五，兩支不會認領到對方那張；標題只擋同一天到期的別的 issue。
- 寫入：`save_issue`，`id` 是那一張，一次帶 `description`（整份報告）、`title`（交通 `[驗收] MM-DD 交通週報 — <一句話結論>`、FFXIV `[驗收] MM-DD FFXIV 週報 — <一句話結論>`，開頭跟上表認領的一字不差）、`state`（`In Review`）。只寫這一張，不動另一支的。
- 寫不進去或判斷不該寫：`PushNotification` 說明卡在哪一步（現行規則）。

## 讀哪些檔

| 讀者 | 讀 |
|---|---|
| 交通驗收 | `VERIFY.md`（共同與「交通」）、`CHECKS.md` 標「交通」的節、`FOCUS-traffic.md` |
| FFXIV 驗收 | `VERIFY.md`（共同與「FFXIV」）、`CHECKS.md` 標「FFXIV」的節、`FOCUS-ffxiv.md` |
| 交通提醒 | `REMIND.md`（共同與「交通」）、`FOCUS-traffic.md` 的「適用週」那一行 |
| FFXIV 提醒 | `REMIND.md`（共同與「FFXIV」）、`FOCUS-ffxiv.md` 的「適用週」那一行 |

- `CHECKS.md` 每一節的標題寫它屬於哪一支；一節同時用到兩支的 log 時拆成兩節（FR-007）。
- 變動檔的「適用週」不等於本期 → 報告第一行寫 `⚠️ FOCUS-<traffic 或 ffxiv>.md 未更新（標的是 <那天>）`，比較基準標「可能過期」（現行規則）。

## 過期提醒（`REMIND.md`）

- 本期：交通＝今天（週一）、FFXIV＝今天（週五）。變動檔「適用週」≥ 本期 → 不提醒，最後一行 `FOCUS-<…>.md 已更新（適用週 <日期>）`。
- 否則推播與日曆事件兩個都做（現行規則）：推播寫 `garyu FOCUS-<…>.md 過期：適用週 <目前值>，應為 <本期>。<驗收那天> 15:00（台北）前要 merge。`，
  日曆事件標題 `garyu：更新 FOCUS-<…>.md（<驗收那天> 15:00 前 merge）`，當天台北 20:00–20:15。驗收那天：交通是本期加 1 天（週二）、FFXIV 是本期加 1 天（週六）。
