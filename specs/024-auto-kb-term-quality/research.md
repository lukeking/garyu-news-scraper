# Research: auto-kb 術語收錄的品質

## R1 待確認的建議存在哪裡

- **Decision**: 新表 `kb_review_queue`（migration 007），主鍵 `jp_term`；`knowledge_base` 不改 schema。
- **Rationale**: 分析（`src/analyzer.py` 的 `load_knowledge_base`）每週讀整個 `knowledge_base` 放進 prompt（`GNS-20261203-95z` 小節 12-20 那段）。
  建議放在另一張表，FR-009「分析讀不到待確認的建議」不靠任何篩選條件就成立，分析的程式不必改。
- **Alternatives considered**:
  - `knowledge_base` 加狀態欄：每個讀術語庫的地方（分析、auto-kb 的已知詞、修補的對照表）都要加篩選，漏一處待確認的值就進了分析或文章，而且不會出聲。
  - 存在 repo 的檔或 Actions artifact：auto-kb 在 Actions 上跑、不 commit；artifact 會過期，確認在本機做，讀不到。

## R2 確認之後怎麼修補文章

- **Decision**: 確認腳本把詞寫進 `knowledge_base`（`auto_generated = false`），刪掉佇列那一列；修補沿用 auto-kb 的 Step 5：術語庫有的詞，文章裡的標記就換掉。
  確認完由維護者手動觸發一次 auto-kb（`gh workflow run auto-kb.yml`），或等下一次排程。
- **Rationale**: Step 5 已經用整個術語庫的 jp→tw 修補標記（「a manually-added term repairs markers written before it existed」），跟現在人工列的寫法相同
  （project memory「KB 寫入做法」：寫 KB、觸發 auto-kb、讀回）。確認腳本只管寫入，修補只有一份程式。
- **Alternatives considered**: 確認腳本自己修補：多一份修補邏輯，跟 Step 5 的 `TW_NORMALISATION`、`IGNORED_MARKERS` 優先順序要保持一致，兩份會漂移。

## R3 術語池的資料從哪來

- **Decision**: auto-kb 每次 run 已經讀全部 FFXIV 文章找標記（Step 2）；Step 5 之後把仍未解的詞寫進 `kb_review_queue`（沒有建議的狀態是 `unresolved`），並刪掉已經進術語庫的詞。
  Worker 新增 `GET /api/term-pool` 讀這張表，前端術語池改讀它。
- **Rationale**: 一張表同時是「待確認的建議」與「整個庫裡還沒定稿的詞」，術語池不分週是自然結果；Worker 每次請求只讀一張小表。
- **Alternatives considered**:
  - 前端抓全部週次：821 篇、33 週，每次開頁都要抓完。
  - Worker 每次請求掃全部 `articles` 找標記：每個請求都讀整個 FFXIV 的 `analysis`。
- **代價**: 術語池在兩次 auto-kb 之間不會更新（例如手動寫進術語庫的詞，要等下一次 run 才從池裡拿掉）；確認腳本刪佇列那一列，確認的詞當下就從池裡消失。

## R4 偏離理由欄位

- **Decision**: 欄位名 `deviation_reason`；只在沒沿用詞根時出現。auto-kb 讀出來放進三態分類與 log，寫進佇列的 `deviation_reason` 欄（片 2）；MUST NOT 進 `knowledge_base` 的列，也不進不發布跑法的 `auto_kb_entries.json` 的寫入列。
- **Rationale**: 輸出上限 4096 tokens；11-30 那次回答了 44 個詞。每一項都帶這個欄位會吃掉上限，被截斷的回答解析失敗、整次沒有收穫（`call_gemini` 三次都失敗就回空清單）。
- **Alternatives considered**: 每一項都帶（空字串表示沿用）：輸出變長，而且「沒寫」與「寫了空字串」在 log 上分不開。

## R5 notes 的第一句與跳過條件

- **Decision**: 取到第一個「。」；notes 空白、第一句是「EN 直查」、或第一句以 ⚠️、`YYYY-MM-DD`、【 開頭時不附。
- **Rationale**: 2026-12-21 對 266 個人工列的第一句分類：人寫的定義或情境 196、12-20 審過譯名而第一句是當初模型寫的 42（照附，已定 2026-12-21）、「EN 直查」19、空白 8、第一句本身是紀錄 1。
  過去 9 次 run 會附上的 12 個人工詞根裡，5 個的 notes 夾著審查紀錄或重開條件，取第一句後 4 個去掉；`獣使い` 只剩「不是 FFXIV 的官方用語」。

## R6 上線時搬進待確認的列（FR-014）

- **Decision**: 選 `auto_generated = true` 且收錄時間晚於 2026-12-20 12:00Z（12-20 回頭審與手動 auto-kb run `50620163192` 之後）的列。2026-12-21 讀到 16 列，全是 12-21 那次 run 收錄的；
  其中 `パーティリスト` 當天依裁示改成人工（id 385），剩 15 列。遷移在片 2 merge 之後跑，到時再讀一次，筆數以那時為準。
- **Rationale**: 12-20 回頭審過的列，改過的已改成人工，沒改的照舊是自動但審過；只看 `auto_generated` 會把審過的 76 列也搬走。
- 那 15 列在 12-21 已經修補了 10 篇文章（log）。遷移腳本列出含各自譯名的文章，寫進佇列那一列，確認時改了譯名的看得到要處理哪幾篇。

## R7 憲章字句

- **Decision**: 片 2 修訂 VI 的兩句、Technology Constraints 的一句（「auto-expanded by `scripts/auto_kb.py`」）與 Operations & Deployment 的一句，MINOR（2.3.2 → 2.4.0）：auto-kb 只提出建議，寫進 `kb_review_queue`；經維護者確認才進 `knowledge_base`；
  標記等確認之後由 auto-kb 修補。「MUST only write terms it can resolve with high confidence」改成對建議的要求（只對有把握的詞提出建議）。
- **Rationale**: 現行字句寫 auto-kb 直接寫進術語庫；片 2 上線後它不再這樣做，憲章要跟行為一致（Governance）。

## R8 SC-002 的實際呼叫

- **Decision**: 片 1 轉 ready 前，取過去 run 裡含詞根的詞（42 個、21 組不重複）組成一批，有詞根段、沒有詞根段各呼叫 2 次，共 4 次（一次 run 只有一次生成式呼叫）。
  用 `GEMINI_MODEL_AUTO_KB`／`GEMINI_MODEL_NAME` 讀到的同一個模型。次數與估算在呼叫前給維護者同意。
- **Rationale**: 規則 `review-loop-bounds`「拿 LLM 的輸出判一道門檻之前，同一份輸入至少取樣 2 次，逐次照實數列出」。
