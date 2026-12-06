# 外部服務：方案、預算與限流設定

憲章原則 IV 規定「每個外部服務都要有寫下來的預算，超過要看得見」，但值不寫在憲章裡——值會變，憲章不該跟著改。
這份是那些值的所在。改方案、換模型、調 timeout，改這份與對應的設定，開一般的 PR，不修憲。

每列附「最後確認」日期：這是快照，以設定檔與實際帳單為準；與現況不符時更新這裡。

| 服務 | 用途 | 方案／預算 | 限流與上限設在哪裡 | 最後確認 |
|---|---|---|---|---|
| Gemini API | 文章分析、熱點彙整、embedding | pay-as-you-go（Tier 1），2026-06-22 由免費層轉換（已定；當時估算全管線約 US$1／月）。預算上限原則上 NT$300／月（已定 2026-10-15），視情況動態調整，當下的值以 AI Studio 的設定為準，這裡不跟著改（已定 2026-12-04；設定幣別是台幣，NT$300 約略低於 US$10，依匯率浮動），由 AI Studio 對 project 設的 Monthly spend cap 執行：到上限 API 暫停到下個月 1 號（生效約延遲 10 分鐘），超過會是看得見的失敗，不是靜默超支。本機 `.env` 與 prod 是同一把 key，實驗也算在同一個 cap 裡。不發布的週報第二級（`weekly-dry-run.yml` 的 `dry-full`）用的也是這把 key，算在同一個預算裡，每次大約多一份週報的用量，呼叫次數印在執行紀錄（`docs/dry-run.md`） | 模型：GitHub 變數 `GEMINI_MODEL_NAME`（`gemini-3.8-flash`，2026-10-19 依評比明寫；2026-10-08～10-19 變數寫 3.7、實際被 Google 轉給 3.8。評比見 `experiments/model-quality-3p8flash-vs-argon/`，下一輪的觸發見 BACKLOG `GNS-20261019-1vk`）；分析間隔：`src/analyzer.py` 的 `analyze_all(delay=…)`；每次篇數：`config/pipeline_config.yml` 的 `ffxiv.max_selected`（FFXIV，缺鍵 20，由 `src/filter.py` 的 `game_deduplicate` 讀；`src/pipeline/ffxiv.py` 的 `max_articles = 30` 沒有任何地方讀，2026-11-11 查：屬性讀取只有 `src/pipeline/traffic.py:87` 交通自己的 `self.max_articles`，`src/pipeline/base.py:8` 是 Protocol 宣告）、digest `max_articles` 與 `max_hot_topics`；embedding 重試：`EMBED_RETRY_BUDGET_SECONDS` | 2026-12-04（預算）；2026-10-19（其餘） |
| GitHub Actions | daily buffer、週報、部署、測試 | repo 是 public，標準 runner 不計分鐘；自訂預算每月 ≤ 2,000 分鐘（近 30 天實測約 148 分鐘） | 每個 workflow job 的 `timeout-minutes`（週報兩支：交通 25、FFXIV 60，不發布的週報 60（2026-11-24 由 30 調高，`GNS-20261123-aqq`），依據寫在各自那一行的註解，2026-11-24 對過；tests 10；其餘 20）。值寫在各 workflow 檔 | 2026-10-13 |
| Supabase | 文章、buffer、熱點報告、KB | Free 方案（Luke 2026-10-15 確認）；預算：免費方案內，不付費。採用 2026-04-29（`0204d17`，由 GitHub artifact 遷入）。`weekly-traffic.yml`、`weekly-ffxiv.yml` 的「Ping Supabase」是防免費 tier 閒置暫停 | 讀取分頁：`src/storage.py` 的 `_fetch_all_pages` | 2026-10-15 |
| YouTube Data API | 交通 YouTube 頻道收集 | 預設免費配額：每天 10,000 units；官方配額文件沒有付費加額，要更多只能走 Quota and Compliance Audits。預算：配額內，不付費（Luke 2026-10-15）。採用 2026-05-15（spec 007，PR `#39`）。用量：每次 run 每個頻道最多 3 個 list 呼叫（`channels`、`playlistItems`、`videos` 各 1 unit），4 個頻道 ≤ 12 units | 每頻道 `max_items`、`lookback_days`（來源設定） | 2026-10-15 |
| Cloudflare（Worker、Pages） | 公開 API、前端 | Free 方案（Luke 2026-10-15 確認）；預算：免費方案內，不付費。採用 2026-04-30（`6aec5ce`）。一個 Worker（沒有 KV、D1 等 binding）、兩個 Pages 專案以 `wrangler pages deploy` 直接上傳 | — | 2026-10-15 |
| 警政署交通事故開放資料（data.gov.tw 12818 即時 A1、13139 即時 A2 月檔、177136 年度逐案；檔案在 `opdadm.moi.gov.tw`） | spec 021 片 3 的量測：定位到的事故對警方逐案紀錄（`scripts/measure_accident_site.py --police`），不進正式週報（FR-013） | 免費、不用 key：三個資料集頁的 `cost` 都是 free，下載網址走 `no-auth` 路徑。預算：不付費。下載量（2026-12-06 對資料集頁列的下載網址各送一次 HEAD，讀 `Content-Length`；13139 的網址跟 2026-11-08 記下的不同，要從資料集頁取）：12818 一個 CSV 2.1 MB；13139 一月一個 ZIP，115 年 1～11 月共 11 個、34.3 MB（解開每個 CSV 約 43～51 MB，11-08 下載的檔量的）；177136 一個 ZIP 43.3 MB（解開 13 個 CSV 共 610 MB，同上）。更新頻率（資料集頁的欄位）：12818、177136 不定期；13139 中文欄位寫每月、英文欄位寫不定期 | 工具本身不下載：`--police` 只讀本機的 CSV、ZIP 或目錄。下載的間隔：一次一個檔，每個檔之間至少 1 秒（提案，同 research R4 抓原文）。`robots.txt`（2026-12-06）：回 200，內容是網站前端的 HTML，跟一個不存在的路徑回的內容逐位元組相同，沒有發布 robots 規則 | 2026-12-06 |

「未記錄」是誠實的空格，不是沒有預算——下次碰到該服務時補上。
