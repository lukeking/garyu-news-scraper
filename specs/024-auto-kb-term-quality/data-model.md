# Data Model: auto-kb 術語收錄的品質

## knowledge_base（既有，不改 schema）

| 欄 | 說明 |
|---|---|
| `jp_term` | 原文，唯一 |
| `tw_term` | 譯名 |
| `en_term`、`category`、`notes` | 英文、類別、說明；notes 第一句是給模型的使用情境（FR-002） |
| `auto_generated` | 是否自動生成；片 2 之後新寫入的都是確認過的，一律 false |

- 只有確認過的詞。分析、修補、詞根段都只讀這張表。
- 表是在 dashboard 建的，repo 原本沒有它的建表 SQL。2026-12-22 從 prod 的 PostgREST OpenAPI 唯讀讀回：`id`（integer，主鍵）、`jp_term`、`tw_term`（text）、`en_term`、`category`、`notes`（text，預設空字串）、`auto_generated`（boolean，預設 false）、`created_at`、`updated_at`（timestamptz，預設 `now()`），全部 NOT NULL。同日從 `pg_catalog` 讀回約束與預設值：`knowledge_base_pkey PRIMARY KEY (id)`，`id` 的預設值是 `nextval('knowledge_base_id_seq')`；`knowledge_base_jp_term_key UNIQUE (jp_term)`。本機測試庫的建表 SQL 照這份寫（`db/knowledge_base.sql`，tasks T029）。

## kb_review_queue（新，migration 007）

| 欄 | 型別 | 說明 |
|---|---|---|
| `jp_term` | text, PK | 標記裡的詞（原文或繁中標記） |
| `status` | text, not null | `unresolved`（還沒有建議）、`suggested`（模型給了建議）、`rejected`（維護者駁回） |
| `suggested_tw`、`en_term`、`category`、`notes` | text | 模型的建議；`unresolved` 時為空 |
| `deviation_reason` | text | 沒沿用詞根時模型寫的理由；沒偏離時為空 |
| `origin` | text, not null | `auto_kb`（auto-kb 寫的）、`migrated`（上線遷移搬來的，FR-014） |
| `article_ids` | bigint[] | `auto_kb`：標記出現在哪幾篇；`migrated`：含原本譯名的文章 |
| `suggested_run` | text | 給出建議的那一次 run（GitHub run id），沒有就空 |
| `created_at`、`updated_at` | timestamptz | |

- RLS 開啟、不給 anon 任何 policy；auto-kb、確認腳本、Worker 都用 service role。`anon`、`authenticated` 的表授權撤掉（已定 2026-12-22）：別的 key 讀到的是權限錯誤，不是 RLS 篩成的 0 列。

### 狀態轉移

```text
（標記出現、術語庫沒有）──auto-kb──▶ unresolved ──auto-kb 送模型、模型回答──▶ suggested
suggested ──維護者確認（可改譯名、英文名、類別與 notes）──▶ 寫進 knowledge_base，刪掉這一列
suggested ──維護者駁回──▶ rejected（不再送模型；術語池照樣列出，不帶建議）
rejected ──維護者確認（給譯名）──▶ 寫進 knowledge_base，刪掉這一列
任何狀態 ──auto-kb 發現這個詞已在 knowledge_base──▶ 刪掉這一列
unresolved（origin = auto_kb）──auto-kb 讀完全部文章、沒有一篇還帶這個標記──▶ 刪掉這一列
（上線遷移）knowledge_base 的自動列 ──▶ suggested（origin = migrated），從 knowledge_base 刪掉（一次性，2026-12-23 做完；`migrate` 子指令在片 3 拿掉，tasks T033）
```

- auto-kb 只送 `unresolved` 的詞給模型（FR-010）；`suggested` 與 `rejected` 不送。
- auto-kb upsert 時不覆寫 `suggested`、`rejected` 的建議欄位，只更新 `article_ids` 與 `updated_at`。

## 已確認的例外（程式常數，`src/term_consistency.py`）

| 欄 | 說明 |
|---|---|
| (新詞, 詞根) | 鍵 |
| 類別 | 玩家俗稱、慣用簡稱、切錯字、系統專稱、都是專有名詞、玩家慣稱 |
| 理由 | 一句，給模型與讀程式的人看 |

- 初始 10 組，來自 PR `#281` 留言（2026-12-21）。
