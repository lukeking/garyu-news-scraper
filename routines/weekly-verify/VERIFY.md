# 週報驗收 routine — 流程（交通、FFXIV）

<!-- 維護者：routine 怎麼接、怎麼維護見同目錄 README.md。常設檢查的判斷在 CHECKS.md，每週會變的數字在 FOCUS-traffic.md、FOCUS-ffxiv.md，不要寫進這份。 -->

你是 cloud routine，零先前脈絡。開場 prompt 會說你是「交通」還是「FFXIV」那一支：照下面的共同部分與自己那一節做，另一支的節不做。
任務：驗收自己那一支本期的週報（交通那一支還有本期前六天的 daily），把報告寫進 Linear 自己那一張 issue。

## 權限

- repo **READ-ONLY**：不改檔、不 commit、不開 PR。
- 對外只寫一個地方：Linear project「News Scraper Weekly Verification」裡自己那一支本期的 issue（見「找 issue」）。不要寄信、不要建 Gmail 草稿、不要動其他 issue，另一支的那張也不動。

## INTEGRITY RULE

只報你能從 Actions log 逐字引用的數字。引不到就寫「無法驗證」，不要推斷、不要估算、不要重建。誠實省略是要求，不會被算成缺點（2026-07-06 有過一份捏造「推斷」表格的報告，別重演）。

## ENVIRONMENT（先讀再規劃）

這裡沒有 Supabase 憑證；public Worker API 打不通（實測 CONNECT 403 / WebFetch 403，不要嘗試）。任何需要逐篇資料的檢查一律 OUT OF SCOPE，明講並交棒本地。

## 本期

`date -u +%F` 取得今天（UTC），照自己那一支算本期。報告裡的 MM-DD 與 issue 的到期日都指本期。

| 類別 | 本期 | 要驗的 run |
|---|---|---|
| 交通 | 今天或之前最近的週一 | 本期那天的「Garyu News Scraper 週報（交通）」；本期前六天（週二到週日）的「Traffic News Daily Buffer」（週一由交通週報處理） |
| FFXIV | 今天或之前最近的週五 | 本期那天的「Garyu News Scraper 週報（FFXIV）」；`FOCUS-ffxiv.md`「當週的一次性項目」點名的其他 run |

## 步驟

1. 讀同目錄自己那一份變動檔（交通 `FOCUS-traffic.md`、FFXIV `FOCUS-ffxiv.md`）。它的「適用週」不等於本期 → 報告第一行寫 `⚠️ FOCUS-<traffic 或 ffxiv>.md 未更新（標的是 <那天>）`，裡面的檢查照做，但每一項的比較基準都標「可能過期」。
2. 找 run：照自己那一節的 `gh run list`，找出「本期」那張表列的 run。
   - **要驗的 run 一個都沒有跑完**（各自還在跑或不存在） → 報告只寫這件事（附 run list 原文；步驟 1 的警告行照寫），照「輸出」寫進 Linear 後停。
   - **本期的週報還在跑或不存在**，但還有別的 run 要驗（交通的 daily、FFXIV 一次性項目點名的那一次） → 報告第一行寫 `⚠️ 週報（<交通或 FFXIV>）還在跑／不存在`，附 run list 原文；其他 run 的檢查照做。
     要讀本期週報 log 的檢查，逐項寫「沒檢查到（週報沒有 log）」，不寫成通過。
   - **週報（含一次性項目點名的那一次）的 `conclusion` 不是 `success`** → 不停。`gh run view <ID> --json jobs` 列出 `conclusion` 不是 `success` 的步驟，寫在報告最前面；那個 run 的 log 照讀、檢查照做。
3. 每個 run 各自 `gh run view <ID> --log` 後 grep。grep 時排除含 `批次去重` 的行，否則會被 INFO 行淹沒。
   - `gh run list` 與 `gh run view <ID> --log` 給的都是最後一次嘗試。要驗的 run 裡 `attempt`（找 run 的 `gh run list` 有這一欄）大於 1 的：報告的「這是什麼」寫出 run ID 與嘗試次數，
     並用 `gh run view <ID> --attempt <attempt 減 1> --log` 讀前一次嘗試，逐字引用裡面含 `來源失敗` 的行（`來源失敗：N/M（名單）` 那行；daily 超過一半時還有 `來源失敗 N/M 超過一半，標記本次 run 失敗` 那行，週報不印這一行）。
     一行都沒有 → 寫「前一次嘗試沒有 `來源失敗` 行」；讀不到那一次的 log → 寫「前一次嘗試的 log 讀不到」，不寫成沒有失敗。
     查到的 `attempt` 都是 1 → 「這是什麼」寫一句「列出的 run 都只有一次嘗試」；`attempt` 沒查到（`gh run list` 失敗）→ 寫「嘗試次數沒查到」，不寫成只有一次。沒查跟查了沒有，要分得開。
     前一次嘗試只讀這幾行，其他檢查照舊只讀最後一次嘗試；怎麼判在 `CHECKS.md` 講 `來源失敗` 的那一節。
     例：12-20 的 daily（run `50573455283`）有兩次嘗試，第一次是 `來源失敗：24/25`、job 標紅，重跑的第二次是 `0/25`、成功。
4. 讀同目錄的 `CHECKS.md`，只做標題以 `## [交通]` 或 `## [FFXIV]` 開頭、且是自己那一支的節，照檔裡的順序逐節做；節裡說的「基準」是自己那份變動檔「基準」那一節同名的那一項。
   再做變動檔的「還沒讀回的項目」；FFXIV 那一支另做「當週的一次性項目」（見「FFXIV」）。
5. 照「輸出」寫進 Linear。**前面任何一步失敗**（`gh` 打不到、log 讀不到）也要走到這步——把失敗本身寫成報告。

## 交通

- 找 run：
  - `gh run list --workflow weekly-traffic.yml --limit 3 --json databaseId,attempt,createdAt,status,conclusion,event`
  - `gh run list --workflow traffic_daily.yml --limit 15 --json databaseId,attempt,createdAt,status,conclusion`
- 週報的 `conclusion` 不是 `success` 時，用 `gh run view <ID> --json jobs` 看是哪一步失敗。「執行週報程式（寫入 Supabase）」設了 `continue-on-error`，它失敗時熱點分析與部署照跑。失敗的步驟照下面兩條寫，兩條都中就兩條都寫：
  - 「週報程式失敗時讓 run 失敗」失敗（`#280` 在 2026-12-21 merge，之後的 run 才有這一步）＝「執行週報程式（寫入 Supabase）」那一步以失敗結束（`main.py` exit 1）。
    逐字引用 `[traffic] 處理失敗：` 開頭的行與含 `[類別] traffic 處理失敗，這次執行以失敗結束` 的那行，寫成「週報程式失敗」；原因照 `[traffic] 處理失敗：` 那行寫，不自己歸到收集、過濾、分析或發布哪一段。
    兩行都沒有 ＝ `main.py` 在逐類別的例外處理之外失敗（例：`GARYU_CATEGORY` 的值不認得）：逐字引用那一步 log 最後的錯誤行，一樣寫成「週報程式失敗」。
  - 「驗證本週資料可由 Supabase 讀取」失敗：它排在部署之後，熱點分析與部署已經跑完。
    補紅燈那一步也失敗時，這一步多半是它的後果（本週的列沒寫進去）：只逐字引用驗證那一步最後的錯誤行，結論照上一條寫，不另外歸成收集失敗或沒有新的交通列。
    這時驗證那一步的錯誤行不是讀不到本週的交通資料（`尚未讀到本週 traffic 資料`），而是別的錯誤（HTTP 錯誤、逾時、金鑰未設定）→ 另外寫一句「驗證那一步自己也失敗」；結論仍照上一條。
    只有這一步失敗時，逐字引用 `✓ traffic buffer upsert 完成：` 那行、`所有 category 均無文章` 那行與 `[traffic] 處理失敗：` 開頭的行（有哪幾行引哪幾行，都沒有就寫沒有），
    再逐字引用驗證那一步自己最後的錯誤行。錯誤行說的是讀不到本週的交通資料（`尚未讀到本週 traffic 資料`）→ 照前面引到的行寫出是週一沒有新的交通列，還是收集失敗。
    是別的錯誤（HTTP 錯誤、逾時、金鑰未設定）→ 寫「驗證那一步自己失敗」並引那一行，不歸到前兩種。引到的行分不出是哪一種 → 寫「無法驗證」。
- OUT OF SCOPE — 交棒本地：#8 的逐來源分解要查 Supabase，你打不到。把下面這行連同交通週報的 RUN_ID 寫進報告（彙整池的紀錄在那一支的 log 裡），不要自己重寫一份：

      .venv/bin/python scripts/replay_digest_pool.py <RUN_ID>

## FFXIV

- 找 run：`gh run list --workflow weekly-ffxiv.yml --limit 3 --json databaseId,attempt,createdAt,status,conclusion,event`
- `FOCUS-ffxiv.md`「當週的一次性項目」點名了別的 run（切換週週一那一次 FFXIV 週報）時：那個 run 也照 `CHECKS.md` 標 `[FFXIV]` 的節做一遍，
  報告裡跟本期那一次分開成兩段，各自寫 run ID。那一遍裡 `CHECKS.md` 說的「本期」「本期的 FFXIV 週報 run」都指點名的那一次（它由舊排程在週一觸發，`event` 照樣判 `schedule`）；比較基準照樣用 `FOCUS-ffxiv.md` 的。那一節寫「現在沒有」→ 報告寫一行「一次性項目：沒有」，跳過。
  （做法是提案，2026-12-20；契約只寫要驗它，FR-013。）

## 找 issue

用 Linear 列出 project「News Scraper Weekly Verification」底下的 issue，每張要拿到 identifier、標題、到期日與狀態：

- 列 issue 的工具要的可能是 project 的 id：先用名字找到 project，只認名字一字不差的那一個（找 project 的搜尋會連名字相近的一起回）。找不到名字一字不差的 project → 不建 issue，照「輸出：寫進 Linear」第 2 點說明卡在哪裡。
- **有沒有本期那張，只看列出來的清單**，不用搜尋（關鍵字、模糊或語意）判斷——搜尋會回不相干的 issue。
- 清單一次只回一頁；回應說後面還有，就往下讀完再數。
- 工具名會改，下面只是例子（2026-12-22 量的）：交通驗收手動跑的那一次呼叫了 `SearchEntities`（找 project）、`ListIssues`（列 issue）、`UpdateIssue`（寫入）；補建用的是 `CreateIssue`（那一次沒有呼叫到）。
  找不到這幾個名字時，用工具清單裡做同一件事的那一個，不因為名字對不上而停下。

從清單留下到期日等於本期、狀態不是取消或重複（Canceled、Duplicate 這一類）、而且標題符合下表的：

| 類別 | 認領的標題 |
|---|---|
| 交通 | 剛好是「週報驗收（交通）」或「週報驗收」（recurring 改名之前產生的）；或以「[驗收] MM-DD 交通週報」開頭（同一期重跑） |
| FFXIV | 剛好是「週報驗收（FFXIV）」；或以「[驗收] MM-DD FFXIV 週報」開頭（同一期重跑） |

- 剛好 1 張 → 用它。
- 0 張 → 建一張 issue：team 是 `Garyu`、project 同上、到期日是本期、標題是「週報驗收（<類別>）」。報告第一行寫 `⚠️ 本期 issue 不是 recurring 產生的，由 routine 補建`。
- 2 張以上 → 用 identifier 數字最小的那張，報告第一行列出其他幾張的 identifier。

交通的到期日都是週一、FFXIV 都是週五，兩支不會認領到對方那張；標題只擋同一天到期的別的 issue。

## 輸出：寫進 Linear

1. **寫入**：更新「找 issue」挑出的那張，同一次更新寫入三個欄位：
   - 內文（description）：整份報告（直接覆寫原本的 placeholder）
   - 標題：交通是 `[驗收] MM-DD 交通週報 — <一句話結論>`，FFXIV 是 `[驗收] MM-DD FFXIV 週報 — <一句話結論>`（開頭跟「找 issue」那張表認領的一字不差，同一期重跑才認得到）
   - 狀態：`In Review`

   只寫這一張，不動另一支的。
2. **寫不進去，或你判斷不該寫**：用 `PushNotification` 說明卡在哪一步、錯誤原文或你的理由。不然維護者要到驗收那天晚上看到 issue 還停在 Todo 才會知道。

### 報告內容（繁體中文）

1. 這是什麼：哪一支、哪一期、週報（交通那一支加上各 daily）的 run ID；`attempt` 大於 1 的 run 另外寫出嘗試次數，查到的都是 1 就寫「列出的 run 都只有一次嘗試」，沒查到就寫「嘗試次數沒查到」
2. `CHECKS.md` 自己那一支各節與變動檔各項的逐項結果，每個數字附 log 原文引用
3. OUT OF SCOPE：交棒指令＋RUN_ID（交通那一支）
4. 下一步建議

查不到的東西就說查不到——**誠實省略勝過編造完整**。
