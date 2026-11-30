# Evaluation: 分層驗收（spec 020）

片 1 的實跑（tasks.md Phase 4，T021 起）。片 1（`#225`）2026-11-16 進 `main`，這裡記的是它在正式執行環境第一次被觸發的結果。
2026-11-17 補了第二級的交通報告那一半（T022）與 `#218` 的接線（T023），在最後三節；最後一節對照 SC-001～SC-003。
沒有另外標明的都是實測。

## 觸發這件事本身（T021 之前量的）

**時間**：2026-11-16（UTC）。對象都是 `main` 的 `5dfff91`。

- **不帶 `level` 觸發**（13:19:54Z，`gh workflow run weekly-dry-run.yml --ref main`）：GitHub 直接拒絕，
  `HTTP 422: Required input 'level' not provided`，沒有產生 run。所以缺少必填輸入的觸發到不了 workflow 裡「檢查 level」那一步。
  選項以外的值（例如 `-f level=formal`）會不會同樣被拒絕，沒有量。
- **workflow 檔進預設分支之後觸發得了**：兩次帶 `level=dry-input` 的觸發都建立了 run。「進預設分支之前觸發不了」那一半沒有量（檔已經在 `main`）。
- **第一次觸發的 run 卡了 40 分鐘才起跑**：run `43874777760`，13:20:10Z 建立，停在 `queued`、0 個 job、`updated_at` 沒動。
  - 卡住期間三種取消都不成立：`gh run cancel` 回 `Cannot cancel a workflow run that is completed`；
    force-cancel 的 API 回 409 `Cannot cancel a workflow run that has not been queued yet`；網頁上的取消回 `Failed to cancel workflow.`。
  - 同一段時間 `production` environment 沒有保護規則、沒有待核准的部署，workflow 沒有 concurrency 設定，repo 沒有別的 run 在跑。
    GitHub 狀態頁的 Actions 是 operational；Pull Requests 是 degraded（merge 逾時，11:59Z 起）。
  - 14:00:24Z 它自己起跑，跟下面那一次重疊 49 秒；14:01 取消成功，停在「執行週報程式（不發布）」（cancelled），後面的步驟都是 skipped。
  - 成因沒查到。排除不了的一點：這次觸發在被 422 拒絕的那一次之後 14 秒。同一個檔、同一個 commit、同一個輸入在 13:58:18Z 重新觸發，6 秒起跑。

## 第一級（T021）：run `43880951609`

**來源**：`gh run view 43880951609 --log`（比對前剝掉全部 CSI 控制碼與時間戳）；
`gh run download 43880951609 -n traffic-pool`、`-n ffxiv-pool`。`analysis-output` 這一級沒有，下載回 `no artifact matches`，符合 contract。

13:58:20Z 建立，14:01:13Z 結束，結論 success。「執行週報程式（不發布）」2 分 15 秒，「週交通熱點分析（不發布）」5 秒。

### 固定行

```text
執行週報程式（不發布）
[不發布] 第一級：只到入選，不呼叫生成式 LLM
[不發布] 略過 upsert_traffic_buffer：19 筆
[不發布] 第一級在 FFXIV 分析 之前停下
[不發布] 生成式 LLM 呼叫 0 次，embedding 呼叫 55 次

週交通熱點分析（不發布）
[不發布] 第一級：只到入選，不呼叫生成式 LLM
[不發布] 略過 expire_buffer_articles：沒有查資料庫，筆數未知
[不發布] 分析的輸入：buffer 642 篇，加上這次收集的 19 篇（其中 0 篇 buffer 裡已經有）
[不發布] 生成式 LLM 呼叫 0 次，embedding 呼叫 0 次
```

- SC-002 的第一級那一半成立：兩支程式的生成式呼叫都是 0 次；embedding 55 次都在「執行週報程式」那一步，交通分析那一步是 0 次。
- 交通分析沒有 `第一級在 … 之前停下` 那一行：這一次沒有任何 bucket 通過 novelty gate，彙整池也沒到門檻，程式沒有走到會呼叫生成式 LLM 的地方。
  「沒跑到那裡」不印行，跟 contract 一致；所以第一級在交通分析裡停下的那一行，這一次沒有被實跑驗到。
- 兩支程式的 log 前綴不同（`main.py` 是 `YYYY-MM-DD HH:MM:SS,mmm [INFO] `，交通分析是 `YYYY-MM-DDTHH:MM:SS INFO <logger>: `）；
  用行首比對 `[不發布]` 的讀法要先剝掉兩種前綴，否則交通分析那四行會被漏掉。

### 計數（SC-001 的第一級那一半）

`counts_before.json` 取於 13:58:41Z，`counts_after.json` 取於 14:01:05Z；七項都取得，比對那一步印 `[計數比對] 結果：7 項都相同`。

| 項目 | 前 | 後 |
|---|---|---|
| 報告數（`hot_topic_reports`） | 58 | 58 |
| 報告數（`articles`） | 2350 | 2350 |
| buffer 筆數 | 678 | 678 |
| 彙整池未分析筆數 | 0 | 0 |
| 術語庫條目數 | 222 | 222 |
| 最後部署時間（`garyu-traffic-news`） | `2026-11-16T13:06:38.654151Z` | 同左 |
| 最後部署時間（`garyu-ffxiv-news`） | `2026-11-16T13:06:38.654151Z` | 同左 |

- 現有的 Cloudflare token 讀得到 Pages 專案，回應有 `result.latest_deployment.created_on`。
- 兩個站的部署時間到微秒都相同，比 `#228` 的 merge（13:06:36Z）晚 2 秒。merge 到 `main` 會讓兩個專案各建一次部署這一點對得上；
  但兩次請求是分開發的，值卻完全相同，是兩個專案真的共用同一個事件時間，還是別的原因，沒有驗。
  本機的 `.env` 沒有 Cloudflare 的金鑰，查不了。能定案的：兩個專案 `latest_deployment` 的 id 各是什麼（Cloudflare 的 dashboard，或計數多印一欄 id）。
- 彙整池這一項讀到 0。11-16 的排程週報發布過一份彙整，池被標成已分析，0 說得通；但 0 分不出「真的沒有」與「`major_category=in.(…)` 的寫法比不中任何列」。
  要一次讀到非 0 才能定案（之後幾天 daily 收進彙整類別的文章之後再取一次）。`limit=1` 配 `count=exact` 在另外四項讀到的都是整張表的總數，
  結果是空的那一種也讀得回 0，不是「未取得」。
- buffer 筆數 678 比執行紀錄的 `buffer 642 篇` 大，符合 `docs/dry-run.md` 的說明（計數不看過期時間）。
- 重疊的那 49 秒裡另一個 run 也是第一級、不寫入，比對沒有受影響。

### 交通：收集、過濾與入選

25 個來源，`來源失敗：0/25`。收集 277 筆，留下 19 筆（正式執行會寫進 buffer 的就是這 19 筆，這次是 `略過 upsert_traffic_buffer：19 筆`）。

| 來源 | 收集 | 新鮮度後 | 關鍵字後 | 來源封鎖後 | 批次去重後 | 向量去重後 | 留下 | 留下且屬彙整匯流的類別（`kept_in_confluence`） |
|---|---|---|---|---|---|---|---|---|
| Google News 機車交通 | 9 | 6 | 6 | 5 | 5 | 1 | 1 | 0 |
| Google News 重機 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Google News 白牌機車 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Google News 機車法規 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Google News Gogoro | 3 | 2 | 1 | 0 | 0 | 0 | 0 | 0 |
| Google News 機車路權 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Google News 機車事故 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 0 |
| Google News 紅黃牌重機 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 中時新聞網 | 100 | 96 | 8 | 7 | 7 | 4 | 4 | 0 |
| Google News 道安統計 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Google News 行人地獄 | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 0 |
| Google News 科技執法 | 14 | 10 | 10 | 8 | 7 | 3 | 3 | 3 |
| Google News 道安會報 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Google News 交通安全基本法 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Google News Vision Zero | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 交通部 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Google News 交通安全教育 | 12 | 10 | 10 | 10 | 10 | 4 | 4 | 4 |
| Google News 處罰條例 | 17 | 10 | 8 | 6 | 6 | 1 | 1 | 0 |
| Google News 禁行機車 | 2 | 2 | 2 | 0 | 0 | 0 | 0 | 0 |
| Google News 機車待轉 | 2 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| Google News 停讓行人 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| UDN 聯合報 | 100 | 94 | 25 | 20 | 18 | 4 | 4 | 0 |
| Google News 交通部道安 | 3 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| Google News 高齡換照 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Google News 人本交通 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 合計 | 277 | 235 | 74 | 59 | 55 | 19 | 19 | 8 |

- 留下的 19 筆依類別：機車事故 5、道安政策 5、科技執法 3、路口安全 2、未分類 4。
- 充實：`GN 充實：19 篇中 19 還原連結、15 補摘要、18 補圖、16 用媒體頁日期、0 失敗`。
- 熱點：通過 novelty gate 的 topic 是 0 個（`selection.json` 的 `hot_topics` 是空的）。
- 彙整（道安政策）：池 8 篇（道安政策 5、科技執法 3），有效 8，門檻 10，這一次不分析（`selected_for_analysis: false`）。
  來源是 Google News 交通安全教育 4、Google News 科技執法 3、Google News 交通部道安 1。這 8 篇都是這次收集、被疊上去的；資料庫裡的彙整池是 0。

### FFXIV：候選池與入選

11 個來源，`來源失敗：0/11`。候選池 9 篇，入選 9 篇：FFXIV JP Forum - DPS 3、FFXIV JP Forum - TANK 2、FFXIV EN Forum - Other Battle Systems 2、
FFXIV JP Forum - HEALER 1、FFXIV EN Forum - Healer Roles 1。最新的一篇發表於 11-13 22:35Z，最舊的 11-09 11:33Z。

### 這一次沒有驗到的

`#225` 內文「沒驗、要等第一次實跑」那幾項裡，第一級碰不到或這一次剛好沒走到的：

- 第一級在交通分析裡停下的那一行（上面「固定行」）。
- 彙整池計數的 `in.(…)` 寫法、兩個站部署時間為什麼相同（上面「計數」）。
- 資料庫讀回的 `published` 是不是 UTC 的 ISO 字串：這一次疊上去的 19 篇裡 `其中 0 篇 buffer 裡已經有`，對照沒有被用到。
- link 已在資料庫、但不在這次讀到的 buffer 裡的收集列會不會被疊上去：同上，沒有出現這種列。
- 第二級才有的幾項（報告全文、`check_report()` 的命中、術語收錄的條目與修補篇數、Gemini 的用量）：T022。

對第二級的影響：觸發當下沒有 topic 通過 novelty gate、彙整池沒到門檻，這時候跑第二級不會產生任何交通報告，
三軸與彙整兩條呼叫路徑不會被走到；T022 的「每份報告的全文」與 T023 要記的四條路徑裡的這兩條，要挑池子夠的時候觸發才驗得到。

## 第二級（T022）：run `43882293476`，FFXIV 與術語收錄那一半

**來源**：`gh run view 43882293476 --log`；`gh run download 43882293476 -n traffic-pool`、`-n ffxiv-pool`、`-n analysis-output`。

2026-11-16 14:06:23Z 建立（14:06:21Z 觸發，幾秒內分到 job），14:12:50Z 結束，結論 success。
「執行週報程式（不發布）」5 分 35 秒，「週交通熱點分析（不發布）」5 秒，「術語收錄（不寫入，只有第二級）」17 秒。

這一次沒有任何交通報告（見「這一次第二級沒有走到的」）；交通報告那一半在 2026-11-17 補跑，見「第二級（T022）：run `44153248836`，交通報告那一半」。

### 固定行

```text
執行週報程式（不發布）
[不發布] 第二級：呼叫 LLM，不寫入、不發布
[不發布] 略過 upsert_traffic_buffer：19 筆
[不發布] 略過 站台檔 pages/ffxiv：9 筆
[不發布] 略過 upsert_articles：9 筆
[不發布] 生成式 LLM 呼叫 9 次，embedding 呼叫 55 次

週交通熱點分析（不發布）
[不發布] 第二級：呼叫 LLM，不寫入、不發布
[不發布] 略過 expire_buffer_articles：沒有查資料庫，筆數未知
[不發布] 分析的輸入：buffer 642 篇，加上這次收集的 19 篇（其中 0 篇 buffer 裡已經有）
[不發布] 生成式 LLM 呼叫 0 次，embedding 呼叫 0 次

術語收錄（不寫入，只有第二級）
[不發布] 第二級：呼叫 LLM，不寫入、不發布
[不發布] 術語收錄的輸入：analysis-output/ffxiv_articles.json 的 9 篇，其中 3 篇帶標記
[不發布] 術語收錄：會寫入 2 條，沒有寫入
[不發布] 略過 articles 的內聯修補：2 筆
[不發布] 生成式 LLM 呼叫 1 次，embedding 呼叫 0 次
```

三支程式的 log 前綴是三種（術語收錄是 `INFO `／`WARNING ` 開頭，沒有時間）；用行首比對固定行的讀法三種都要剝。

### 計數（SC-001 的第二級那一半）

`counts_before.json` 取於 14:06:40Z，`counts_after.json` 取於 14:12:41Z；七項都取得，值跟第一級那一次完全相同
（58／2350／678／0／222／兩個站都是 `2026-11-16T13:06:38.654151Z`），比對印 `[計數比對] 結果：7 項都相同`。
術語庫條目數在術語收錄跑過之後仍是 222。

### FFXIV 逐篇分析與術語收錄（SC-002 的第二級那一半）

- 候選池 9 篇、入選 9 篇，跟第一級那一次相同。`=== 開始 AI 分析，模型尾段=flash，maxOutputTokens=8192，共 9 篇（間隔 6s，預估 0.9 分鐘）===`，9 篇都是 `✓ 分析完成`。
- `analysis-output/ffxiv_articles.json`：`run_mode` 是 `dry-full`，9 篇，每一篇的 `analysis` 都讀得回來（轉成 JSON 字串 436～570 個字元），其中 3 篇帶 `[[` 標記，跟術語收錄讀到的「3 篇帶標記」一致。
- `main.py` 結尾的 KB MISS 清單 8 個詞（6 個帶標記、2 個未標記）；術語收錄發現未知術語 6 個，會寫入 2 條，4 個仍待審查。
- `analysis-output/auto_kb_entries.json`：`entry_count` 2。會寫入的兩條是 `三連魔 → 三連詠唱`（Triplecast，技能）與 `ペット → 寵物`（Pet，系統），都是 `auto_generated: true`；譯名對不對沒有判讀。
- 術語修補篇數這一次是 2 筆，只含這次輸出裡帶標記的文章；正式執行修補的是資料庫裡所有帶標記的 FFXIV 列（`#225` 內文的已知差異，沒有另外量）。

### Gemini 的用量（spec 的假設「第二級與正式執行共用額度不會讓正式週報額度不足」）

- 這一次送出的請求：生成式 10 次（FFXIV 逐篇 9、術語收錄 1、交通分析 0），embedding 55 次。重試也算在內，沒有看到重試的行。
- 執行紀錄不印 token 數與金額，所以這一次花了多少、佔 `docs/external-services.md` 的月預算（NT$300）多少，從紀錄算不出來。
- `docs/external-services.md` 寫的「每次大約多一份週報的用量」：就請求數來說，這一次不超過一份正式週報（少了交通報告那幾次）。
  這是用請求數推的，不是量到的金額；能定案的是 AI Studio 上那個 project 在觸發前後的花費。假設還沒有被實測到。

### 這一次第二級沒有走到的

- 交通報告：通過 novelty gate 的 topic 0 個，彙整池 8 篇（門檻 10）。三軸與彙整都沒有呼叫，`analysis-output` 裡沒有 `traffic_reports.json`，
  `check_report()` 一次都沒有跑。所以「每份報告的全文讀不讀得回來」與「`check_report()` 的命中」沒有驗到。
- 沒有報告時 `traffic_reports.json` 不產生，執行紀錄也沒有一行寫「沒有報告，不寫這個檔」；讀的人要從 `無 bucket 達到 min_threshold，跳過本週熱點發布`
  與 `selection.json` 推回來。要不要補一行，未定。
- 第一級那一節列的幾項（彙整池計數的 `in.(…)`、兩個站部署時間相同、`published` 的格式、不在 buffer 裡的既有 link）這一次同樣沒有碰到。

補的那一次：2026-11-17 彙整池到 16（資料庫裡 10 篇加當次收集的 6 篇），見下一節。
三軸要有 topic 通過 novelty gate，到 11-17 為止不發布的執行沒有一次有；改由本機重播驗，見「`#218` 的接線（T023）」。

## 第二級（T022）：run `44153248836`，交通報告那一半

**來源**：`gh run view 44153248836 --log`；`gh run download 44153248836 -n traffic-pool`、`-n analysis-output`（兩個產物保留到 2027-02-15）。2026-11-18 讀的。

對象是 `main` 的 `e794581`（`#218` 的 merge commit），`level=dry-full`、`category=traffic`。2026-11-17 18:56:41Z 建立，18:58:57Z 結束，結論 success。
「執行週報程式（不發布）」1 分 17 秒，「週交通熱點分析（不發布）」23 秒；「術語收錄」那一步是 skipped（只有 `ffxiv` 的第二級跑）。

### 固定行

```text
執行週報程式（不發布）
[不發布] 第二級：呼叫 LLM，不寫入、不發布
[類別] 只跑 traffic；略過 ffxiv（GARYU_CATEGORY）
[不發布] 略過 upsert_traffic_buffer：11 筆
[不發布] 生成式 LLM 呼叫 0 次，embedding 呼叫 57 次

週交通熱點分析（不發布）
[不發布] 第二級：呼叫 LLM，不寫入、不發布
[不發布] 略過 expire_buffer_articles：沒有查資料庫，筆數未知
[不發布] 分析的輸入：buffer 655 篇，加上這次收集的 11 篇（其中 0 篇 buffer 裡已經有）
[不發布] 略過 upsert_hot_topic_report：1 筆
[不發布] 略過 mark_articles_analyzed：0 筆
[不發布] 略過 站台檔 pages/traffic/hot_topics.json：1 筆
[不發布] 生成式 LLM 呼叫 1 次，embedding 呼叫 0 次
```

- `--- [traffic] 開始處理 ---` 1 行，`[ffxiv]` 的 0 行。
- `mark_articles_analyzed：0 筆` 是池裡沒入選的殘餘（池 16、入選 16）。入選那 16 篇的已分析標記，正式執行是在 `upsert_hot_topic_report` 裡寫的，
  算在那一行的 1 筆裡，沒有另外印篇數（`scripts/traffic_weekly_analysis.py` 的「消耗」那一段、`src/storage.py` 的 `upsert_hot_topic_report`）。

### 計數（SC-001）

`counts_before.json` 取於 18:57:04Z，`counts_after.json` 取於 18:58:47Z；七項都取得，比對印 `[計數比對] 結果：7 項都相同`。

| 項目 | 前 | 後 |
|---|---|---|
| 報告數（`hot_topic_reports`） | 58 | 58 |
| 報告數（`articles`） | 2373 | 2373 |
| buffer 筆數 | 701 | 701 |
| 彙整池未分析筆數 | 10 | 10 |
| 術語庫條目數 | 222 | 222 |
| 最後部署時間（`garyu-traffic-news`） | `2026-11-17T18:54:42.282926Z` | 同左 |
| 最後部署時間（`garyu-ffxiv-news`） | `2026-11-17T18:54:42.282926Z` | 同左 |

- 彙整池未分析筆數第一次讀到非 0，拿另一條路對過：交通分析是讀整個 buffer 之後在程式裡挑類別（`select_digest_pool`，不經 `in.(…)`），這一次的池是 16 篇；
  `selection.json` 入選的 16 個 link 裡有 6 個在 `collected.json`（當次收集、被疊上去的，等於 `kept_in_confluence` 的合計），其餘 10 個來自資料庫，跟計數的 10 相同。
  所以 `major_category=in.(…)` 的寫法比得中列，T021 那一節留下的疑問有了答案。
  限制：只對了這一次；計數不看過期時間、分析會先濾掉過期的，兩邊相等表示這一次彙整類別裡沒有已過期而還沒刪的未分析列。
- 兩個站的部署時間又是到微秒都相同，比 `#218` 的 merge（18:54:39Z）晚 3 秒，跟 11-16 那次（`#228` merge 之後 2 秒）同一個形狀：兩次都是 merge 到 `main` 之後的那一次部署。
  兩個專案是不是共用同一個事件時間仍沒有驗；能定案的做法不變（兩個專案 `latest_deployment` 的 id 各是什麼）。
- buffer 筆數 701 比執行紀錄的 `buffer 655 篇` 大，原因同 T021 那一節（計數不看過期時間）。

### 交通：收集、過濾與入選

25 個來源，`來源失敗：0/25`。收集 296 筆，留下 11 筆（正式執行會寫進 buffer 的就是這 11 筆）。逐來源的數字在 `traffic-pool` 的 `collected.json`，這裡只記合計：

| 收集 | 新鮮度後 | 關鍵字後 | 來源封鎖後 | 批次去重後 | 向量去重後 | 留下 | 留下且屬彙整匯流的類別（`kept_in_confluence`） |
|---|---|---|---|---|---|---|---|
| 296 | 244 | 76 | 64 | 57 | 11 | 11 | 6 |

- 留下的 11 筆依類別：道安政策 5、機車事故 3、行人事故 2、路權政策 1。
- 充實：`GN 充實：11 篇中 11 還原連結、10 補摘要、10 補圖、9 用媒體頁日期、1 失敗（失敗網域：news.pchome.com.tw）`；`[充實後過時] 擋下 0/11 篇`。
- 熱點：4 個 bucket（都是機車事故，分數 1.681～16.964，門檻 1.50）都被 novelty gate 壓下（`prior=yes … → suppress`），
  `本週熱點 topic（通過 novelty gate）：[]`，三軸沒有呼叫。
- 彙整（道安政策）：`digest[道安政策] pool=16 effective=16 threshold=10 → TRIGGER`。池組成是道安政策 12、科技執法 2、路權政策 1、交通工程 1；
  7 個來源，最大的是 Google News 交通安全教育 7 篇（43.8%）。

### 彙整報告與 `check_report()`（SC-002 的第二級，交通那一半）

- `analysis-output/traffic_reports.json`：`run_mode` 是 `dry-full`，`report_count` 1。那一份是 `道安政策 · 彙整`（`template` 是 `digest`，`week_start_date` 2026-11-16），
  執行紀錄有 `✓ 彙整分析完成：道安政策 · 彙整 (2026-11-16)`。
- 全文讀得回來：`report_text` 1515 個字元，四節都在（本期概覽、分節彙整、待追蹤、僅標題）；`source_article_links` 16 筆，每筆有 `link`、`title`、`summary`。
- `check_report()`：八類裡命中 1 個，`date_unlabeled` 的「11 月 13 日」；其餘七類（`missing_section`、`id_out_of_range`、`title_only_in_sections`、`self_count`、
  `independence_claim`、`replacement_new_number`、`deletion_over_cap`）都是空的。產物裡標的是「未經逐條判定」。
- 那一個命中的逐條判定（2026-11-18）：報告寫「11 月 13 日台南市議員…舉行聯合記者會… [2]」；[2] 的摘要寫「今（13）日舉行聯合記者會」，發表於 2026-11-13T10:42Z。
  事件日是來源自己寫的，報告沒有寫錯；`_date_unlabeled` 認不得「今（13）日」這種寫法，跟 018 `evaluation.md`「重生成仍有命中的 `date_unlabeled`：逐條判定」記的是同一種誤報。
- 其餘的日期沒有逐句判：那是 `GNS-20261108-sx9` 的完成標準，不在這一份的範圍。讀全文時看到、沒有判定的一處：「待追蹤」第一條寫「交通部預計自 2026 年 5 月 31 日起實施」，
  [6] 的摘要與同一份報告的分節寫的都是「自 2026 年 5 月 31 日起實施」（已經實施）。`check_report()` 沒有一類看這個。

### Gemini 的用量（接 `43882293476` 那一節的同名小節）

- 這一次送出的請求：生成式 1 次（彙整），embedding 57 次（都在「執行週報程式」那一步）。沒有看到重試的行。
- 兩半合起來，一次完整的第二級是生成式 11 次上下（FFXIV 逐篇 9、術語收錄 1、彙整 1）、embedding 57 次上下；這幾次都沒有三軸報告。
- 執行紀錄仍然不印 token 數與金額，花費佔月預算（NT$300）多少算不出來。第二級走的是跟正式執行相同的呼叫點，同一批輸入下請求數不會比一份正式週報多
  （推論，依據是程式路徑相同，不是量到的金額）。
- 量到的只有：2026-11-16～11-17 四次第二級（`43882293476`、`44146148712`、`44146168333`、`44153248836`）合計生成式 22 次，另外本機重播 2 次（同一把 key），
  沒有一次因為額度失敗。月上限到了的話 API 會暫停、呼叫會失敗（`docs/external-services.md`），這幾次都沒有發生。
- 假設「第二級與正式執行共用額度不會讓正式週報額度不足」：用請求數對過，金額沒有量。能定案的仍是 AI Studio 上那個 project 在觸發前後的花費。

### 這一次沒有走到的、沒有做的

- 三軸報告：Actions 上到現在沒有走到，改由本機重播驗（下一節）。
- `category=ffxiv` 沒有對 merge 之後的 `main` 再觸發一次。T022 在 `#218` 改過的字寫兩類各觸發一次；FFXIV 與術語收錄那一半用的是 11-16 的 `43882293476`
  （拆類別之前，一次跑兩類）。拆類別之後的 `ffxiv` 第二級跑過一次，是對 `#218` 分支的 `44146168333`（`4277fde`）；`4277fde` 到 `e794581` 只差 `docs/dry-run.md` 與
  `specs/BACKLOG.md`（`git diff --stat 4277fde e794581`），程式與 workflow 相同。再跑一次不會改變任何判斷，所以沒有跑。
- 資料庫讀回的 `published` 格式、link 已在資料庫但不在這次讀到的 buffer 裡的收集列：這一次仍是 `其中 0 篇 buffer 裡已經有`，沒有碰到。
- 沒有報告時不產生 `traffic_reports.json`、也沒有一行說明：這一次有報告，沒有碰到；要不要補一行仍未定。

## `#218` 的接線（T023）

紀錄的正本是 `#218` 的留言 `issuecomment-6957055844`（FR-022 要它記在那個 PR 上）；這裡是摘要。四次 run 的執行紀錄 2026-11-18 重新讀過，跟留言一致；本機重播沒有重跑，照留言寫。

對 `feat/per-function-gemini-models` 觸發四次（2026-11-17），都 success，每一次都是 `[計數比對] 結果：7 項都相同`：

| run | 級 | `category` | 跑在 | 生成式／embedding |
|---|---|---|---|---|
| `44136150021` | 第一級 | `traffic` | `45a3be0` | `main.py` 0／57，交通分析 0／0 |
| `44136176586` | 第一級 | `ffxiv` | `45a3be0` | 0／0 |
| `44146148712` | 第二級 | `traffic` | `4277fde` | `main.py` 0／56，交通分析 1／0 |
| `44146168333` | 第二級 | `ffxiv` | `4277fde` | `main.py` 9／0，術語收錄 1／0 |

- 對分支觸發時 GitHub 認的是分支上的 `category` 輸入（當時 `main` 的 workflow 還沒有這個輸入），沒有被拒絕。
- 四次都印 `[類別] 只跑 …；略過 …（GARYU_CATEGORY）`，自己那一類的 `--- [...] 開始處理 ---` 1 行。

四條呼叫路徑讀到的模型設定。六個分模型變數在正式環境都沒設，走到的每一條都退回共用的設定；四次的執行紀錄裡 `Gemini 呼叫用這條路徑自己的設定` 是 0 行。

| 路徑 | 走到了嗎 | 依據 |
|---|---|---|
| FFXIV 逐篇 | 走到，9 篇，共用的設定 | `44146168333`：`=== 開始 AI 分析，模型尾段=flash，maxOutputTokens=8192，共 9 篇…` |
| 彙整 | 走到，1 份，共用的設定 | `44146148712`：`digest[道安政策] pool=16 effective=16 threshold=10 → TRIGGER`、`✓ 彙整分析完成：道安政策 · 彙整 (2026-11-16)` |
| 術語收錄 | 走到，共用的設定 | `44146168333`：`發現未知術語 7 個`、`[不發布] 術語收錄：會寫入 2 條，沒有寫入` |
| 三軸 | Actions 上沒有走到 | `44146148712`：`本週熱點 topic（通過 novelty gate）：[]` |

- 三軸改用本機重播補驗（已定 2026-11-18）：`scripts/replay_report_review.py --week 2026-11-02 --topic "機車事故 · 中時" --regenerate`，在 `4277fde` 的程式上走真呼叫兩次，都走得通。
  變數都不設那一次在共用的 `maxOutputTokens=8192` 下印了 `⚠️ 輸出被截斷（MAX_TOKENS）`，報告三節仍在；在行程的環境裡設三軸自己的三個變數那一次印出
  `Gemini 呼叫用這條路徑自己的設定：模型尾段=flash，maxOutputTokens=16384，timeout=300.0 秒`，沒有截斷的警告。各一次取樣；跟正式接線的差別（本機、Python 3.12、變數設在行程裡）在留言裡。
- 這四次補驗到 T021 那一節列為沒驗到的一項：第一級在交通分析裡停下的那一行。`44136150021` 彙整池到門檻（`→ TRIGGER`），
  印出 `[不發布] 第一級在 熱點分析 之前停下`，那一步生成式 0 次。
- 沒有驗到的：三軸在 Actions 上的實跑；分模型變數在 Actions 上設了值之後的行為（2026-11-23 之前不設）；兩支正式的 workflow（第一次是 11-23 的排程）。

## 對照 SC-001～SC-003（到 2026-11-18）

- **SC-001**（片 1 的 Gate）：第一級 3 次（`43880951609`、`44136150021`、`44136176586`）、第二級 4 次（`43882293476`、`44146148712`、`44146168333`、`44153248836`）都 success，
  每一次七項計數前後相同。對 `main` 的是 `43880951609`、`43882293476`、`44153248836`，另外四次對 `#218` 的分支。卡住後被取消的 `43874777760` 沒有跑到比對，不算在內。
- **SC-002**：第一級三次的生成式呼叫都是 0 次。第二級的 FFXIV 逐篇（9 篇）、彙整報告（1 份）的全文與術語收錄的條目都從產物讀回。
  三軸報告沒有在不發布的執行裡產生過，「每一份」裡三軸那一種還沒有樣本。
- **SC-003**：`#218` merge 之前、沒有經過排程週報，取得四條路徑的紀錄；其中三條在正式執行環境，三軸那一條是本機重播，不是正式執行環境。
- 還不知道的：兩個站的最後部署時間為什麼相同；第二級的花費；資料庫讀回的 `published` 格式與不在 buffer 裡的既有 link；三軸在 Actions 上的實跑。

## 讀回 SC-006（T037）：片 1 之後第一次排程的週報

**來源**：`gh run view <ID> --log`（剝掉 CSI 控制碼與時間戳；`[不發布]` 用 `grep -F`，不限行首）、`gh run view <ID> --json jobs`、`gh run list --workflow auto-kb.yml`。2026-11-30 讀；Actions 的紀錄保留 90 天。

是哪一次：片 1（`#225`）2026-11-16 12:38Z merge（`ef36fa5`）；11-16 的排程週報（`weekly.yml` `43798739037`）03:31Z 起跑，在 merge 之前。
之後第一次排程是 11-23，也是拆成兩支之後的第一次：交通 `weekly-traffic.yml` `45112686692`（04:34Z）、FFXIV `weekly-ffxiv.yml` `45124546806`（06:30Z），
兩支都是 `schedule`、success，跑在 `9e0caa9`，`ef36fa5` 是它的祖先。

照 FOCUS 第 (0) 節的四條讀，跟片 1 之前的 11-16 比：

| 項目 | 11-16 `43798739037` | 11-23 交通 `45112686692`／FFXIV `45124546806` |
|---|---|---|
| 含 `[不發布]` 的行 | 0 | 0／0 |
| `✓ traffic buffer upsert 完成：` | 1 行（6 筆新增） | 1 行（13 筆新增） |
| `已清理過期 buffer：` | 1 行（89 筆） | 1 行（128 筆） |
| `✓ hot_topic_report upserted:` | 1 行（道安政策 · 彙整） | 1 行（道安政策 · 彙整） |
| 彙整池標記（`已標記 … 篇文章為 hot_topic_analyzed`、`mark_articles_analyzed：已標記`） | 25 篇、15 篇 | 25 篇、11 篇 |
| `✓ hot_topics.json 已寫入：` | 1 行 | 1 行 |
| `✓ Supabase upsert 完成：`（FFXIV） | 1 行（10 筆，W47） | 1 行（12 筆，W48） |
| `=== 發布完成（`（FFXIV） | 1 行 | 1 行 |
| `Deploy Traffic Pages to Cloudflare` | success | success（交通那一支） |
| `Deploy FFXIV Pages to Cloudflare` | success | success（FFXIV 那一支） |
| `auto-kb.yml` 的連帶觸發 | `43799372113`，`workflow_run`，success | `45125278122`，`workflow_run`，success，FFXIV 那一支結束後；log 裡含 `[不發布]` 的行 0 |

- 對照組：同一個 `grep -F '[不發布]'` 在第一級 `43880951609` 數到 8 行，所以上表的 0 不是比對寫錯。
- 11-23 那天 `auto-kb.yml` 只有一個 `workflow_run` 的 run，交通那一支沒有觸發它。
- SC-006 成立：寫入與發布的項目跟前一週同類，沒有一項被不發布的邏輯略過。FOCUS 的第 (0) 節同一個 PR 拿掉。

**SC-008 的提醒**（T039 的前一半，紀錄先寫在這裡）：2026-11-30 開 session 時 SessionStart 列出
`GNS-20261129-57k due 2026-11-30 (today; opened 2026-11-29, reminded 0×, deferred 0×)`。同一個 PR 把那一列的 `due:` 換成 `on: {"skill":["speckit-tasks"]}`：
SC-007 要等 `GNS-20261108-2zc` 拆 task，`2zc` 排在 `GNS-20261115-raw` 之後（已定 2026-11-30），日期定不出來。
