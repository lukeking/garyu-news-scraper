# FOCUS 過期提醒（交通、FFXIV）

你是 cloud routine，零先前脈絡。開場 prompt 會說你是「交通」還是「FFXIV」那一支。只做下面這件事：不改 repo、不開 PR、不動 Linear。

為什麼有這支：每支週驗收在驗收那天 07:00Z 從 `main` 讀自己那份 FOCUS 變動檔，「適用週」要在那之前滾到本期。
09-28 那次 FOCUS 沒更新，routine 照舊版跑，沒有任何東西出聲。這支只負責在過期時讓維護者當場知道。
Linear 不能當通道：維護者手機的 Linear 通知是關的，而且 routine 以維護者的帳號做的動作不會產生通知。
交通每週一 04:00Z、FFXIV 每週五 04:00Z，各自在自己的週報那天檢查（已定 2026-12-19，spec 023 FR-009）。

| 類別 | 檢查的檔 | 本期 | 驗收那天 |
|---|---|---|---|
| 交通 | `routines/weekly-verify/FOCUS-traffic.md` | 今天（週一） | 本期加 1 天（週二） |
| FFXIV | `routines/weekly-verify/FOCUS-ffxiv.md` | 今天（週五） | 本期加 1 天（週六） |

下面的 `<檔名>` 是自己那一支檢查的檔名（`FOCUS-traffic.md` 或 `FOCUS-ffxiv.md`）。

## 1. 判定

1. 用 `date -u +%F` 取今天（UTC），照上表算本期與驗收那天，格式都是 `YYYY-MM-DD`。
2. 讀自己那一支檢查的檔（已 checkout 的 `main`），找 `適用週：YYYY-MM-DD` 那一行。
3. 適用週 ≥ 本期 → 已更新：不通知，最後一行回報 `<檔名> 已更新（適用週 <日期>）`，結束。
4. 其他情況（較舊、找不到那行、檔案不存在）→ 過期，做第 2 節。

## 2. 通知：兩個都做，一個失敗不影響另一個

**(a) 推播**：用 `ToolSearch` 載入 `PushNotification`，呼叫一次，`status` = `proactive`，`message` =
`garyu <檔名> 過期：適用週 <目前值>，應為 <本期>。<驗收那天> 15:00（台北）前要 merge。`
逐字記下工具回傳值。

**(b) 日曆事件**：用 Google Calendar connector 在 primary 日曆建事件：

- `summary`：`garyu：更新 <檔名>（<驗收那天> 15:00 前 merge）`
- 時間：今天 20:00–20:15，`timeZone` = `Asia/Taipei`。若台北時間已過 19:50，改成現在起 10 分鐘後開始、長 15 分鐘。
- `overrideReminders` = `[{"method": "popup", "minutes": 0}]`，`availability` = `AVAILABILITY_FREE`，`notificationLevel` = `NONE`。
- `description`：適用週目前是 <目前值>、應為 <本期>；更新步驟見 `routines/weekly-verify/README.md`「每週維護」；驗收報告在 Linear project「News Scraper Weekly Verification」。

建完用回傳的 event id 讀回一次（`get_event`），確認事件存在、開始時間是你要的那個。

## 3. 回報

最後一行：`<檔名> 過期（<目前值>，應為 <本期>）→ 推播：<回傳值或失敗原因>；日曆：<event id 與開始時間，或失敗原因>`。
