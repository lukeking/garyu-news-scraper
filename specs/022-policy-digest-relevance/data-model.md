# Data Model: 政策彙整的選材判實質（GNS-007）

不改資料庫 schema。下面是程式與紀錄裡的形狀。

## 有效池（程式內）

某一次週報、某一個彙整類別，品質分數 ≥ `quality_floor` 的文章，照分數降冪排好。每篇用到的欄位：`link`、`title`、`summary`、`source`、`initial_quality_score`。
是否只有標題由 `_is_title_only_article` 判。

## 收錄判定（程式內，2026-12-31 改）

| 欄位 | 說明 |
|---|---|
| `link` | 對回有效池的那一篇 |
| `verdict` | `收`、`不收` 或 `有疑慮`（第二步看完還決定不了的，不選進，FR-014） |
| `reason` | 一句原因 |
| `basis` | 判的時候看到什麼：`標題`、`內文`、`簡介`、`只有標題`（FR-005 的 log 標示用） |

整池的判定是全有或全無：回應不合契約（`contracts/relevance-judge.md`）就當作判斷沒有執行，退回現行選材（FR-006）。

## 選材結果（程式內）

- `selected`：判收的照分數取前 `max_articles` 篇，不補滿。
- `excluded`：判不收與有疑慮的每一篇（連同判定、原因與依據）。
- `effective_count`：觸發用，跟判斷無關，不變（FR-013）。

## 重播基準（`baseline.jsonl`，片 1）

一行一篇，只放公開的欄位：

| 欄位 | 說明 |
|---|---|
| `week` | 週報的週一（`YYYY-MM-DD`） |
| `run` | 那一次週報的 run id |
| `title`、`link` | 文章 |
| `selected` | 當時有沒有被選進報告 |
| `verdict` | `切題` 或 `離題` |
| `reason` | 一句原因 |
| `basis` | `標題` 或 `摘要`（判定時這篇有的資料） |
| `judged_by` | `裁定`（`relevance-rulings.jsonl` 那一列）、`審閱`（12-13 審閱的 agent 判讀）或 `agent`（片 1 新判） |
| `reviewed` | 維護者複核過（離題的都要，FR-002） |

改判另外記原判、新判與理由，不覆寫原列（FR-011）：寫在 `baseline-revisions.jsonl`，一行一篇（`week`、`title`、`link`、`from`、`to`、`reason`、`decided`）；讀基準的一律先套用它。

## 收錄價值的紀錄（`inclusion-rulings.jsonl`，片 4）

一行一篇，跟 `verdict` 是兩個條件，分開記（已定 2026-12-26）。只記錄，不拿來算分，也不放進 prompt 當例子（已定 2026-12-31）。160 列：128 篇複核與三步量測的 128 列，加上 2026-12-25 改判離題、主體其實是交通的 32 列（從 `baseline-revisions.jsonl` 搬來）。

| 欄位 | 說明 |
|---|---|
| `week`、`title`、`link` | 對回 `baseline.jsonl` 的那一列 |
| `inclusion` | `收`、`不收` 或 `未定`（列 219：看過內文重點之後是一半一半；列 223：最後一次回覆的依據已經不成立，沒有重問） |
| `seen` | 判的時候看到什麼：`標題`、`摘要` 或 `內文`（多半是 agent 濃縮的重點，不是全文） |
| `knew_model_answer` | 判之前是不是已經知道模型的答案（2026-12-28 判的 13 列裡有 10 列） |
| `reason` | 一句理由；沒有另寫的照實記 |
| `decided` | 最後一次判的日期 |

## 裁定集（`relevance-rulings.jsonl`，已有）

`week`、`title`、`link`、`ruling`（切題／離題）、`reason`、`basis`（標題／摘要／全文）、`decided`。78 列，維護者逐篇裁定（2026-12-13）。
