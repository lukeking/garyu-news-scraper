# Implementation Plan: auto-kb 術語收錄的品質

**Branch**: `024-auto-kb-term-quality` | **Date**: 2026-12-21 | **Spec**: `specs/024-auto-kb-term-quality/spec.md`
**Input**: Feature specification from `specs/024-auto-kb-term-quality/spec.md`

## Summary

兩部分。詞根一致性：auto-kb 送模型時附上詞根的譯名、人工詞根 notes 的第一句、詞根的已知例外與理由；模型沒沿用詞根時在那一項多寫一個理由欄位，生成後分三種印 log（PR `#281` 已做了詞根譯名與事後檢查）。
收錄前經人確認（`GNS-20261203-95z`）：模型的回答不再寫進 `knowledge_base`，改寫進新表 `kb_review_queue`；同一張表也記錄所有還沒定稿的詞，術語池改讀它，所以不分週。
維護者在 agent session 用 `scripts/kb_review.py` 確認或駁回；確認的詞以人工列寫進 `knowledge_base`，修補沿用 auto-kb 現有的 Step 5（術語庫有的詞就換掉文章裡的標記）。
上線時，12-20 回頭審之後自動收錄的 15 列搬進待確認（研究 R6）。分四片：詞根提示（`#281`）、收錄前經人確認（含憲章修訂）、術語池、讀回。

## Technical Context

**Language/Version**: Python 3（GitHub Actions 上是 3.11）；Worker 與前端是 JavaScript
**Primary Dependencies**: supabase-py、requests（Gemini REST）；Cloudflare Worker（`workers/api/`，PostgREST）；Cloudflare Pages（`pages/`）
**Storage**: Supabase：`knowledge_base`（不改 schema）、新表 `kb_review_queue`（migration 007）、`articles`（只修補標記，不改 schema）
**Testing**: `python -m pytest tests/unit`（auto-kb、詞根、確認腳本，假 client；遷移的測試隨 `migrate` 在片 3 拿掉）；`python -m pytest tests/integration`（新表，本機 Supabase 54331／54332）；`npm test`（`pages/shared/app.js` 的術語池），以及 Worker 的 `/api/term-pool`（`tests/js/` import Worker 那支檔，已定 2026-12-24）
**Target Platform**: GitHub Actions（auto-kb，跟在 FFXIV 週報後面）；Cloudflare Worker／Pages（merge 到 `main` 自動部署）；維護者的 agent session（確認）
**Project Type**: 排程的資料 pipeline ＋ 公開 API ＋ 靜態頁
**Performance Goals**: 不適用；auto-kb 一次 run 仍是一次生成式呼叫（最多重試 3 次），輸出上限 4096 tokens 不變
**Constraints**: 本機的 Gemini 金鑰與 prod 同一把，實際呼叫會計費（SC-002 先估次數、經維護者同意）；prod 的 schema 是手動在 dashboard 套用的（`CLAUDE.local.md`），新表要在片 2 merge 之前套好；Worker merge 即部署
**Scale/Scope**: 術語庫 385 列；auto-kb 一次 run 10～74 個未知詞（`GNS-20261203-95z` 小節的六週數字、12-21 的 40 個）；FFXIV 文章 821 篇（12-20 重掃）

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

照 `.specify/memory/constitution.md` 2.3.2 逐條對（設計前、設計後各一次；設計後多了一條要修訂的字句，見 VI）：

- **I. Pipeline Integrity**：✅ auto-kb 不是 pipeline 的 stage，跑在 FFXIV 週報之後。新的放棄路徑（已有建議、已駁回、格式不合、表讀不到）各自印原因（FR-012、`contracts/review-queue.md`）。
  auto-kb 讀不到 `kb_review_queue` 時照現行讀不到 `knowledge_base` 的做法印錯誤並結束，不送模型、不修補。
- **II. Configuration over Code**：✅ 沒有新的來源、模型或憑證；例外表與使用情境的跳過條件是程式常數（跟 `TW_NORMALISATION` 同一類，有測試鎖住），不是 prod 設定。
- **III. Idempotency & Deduplication**：✅ `kb_review_queue` 以 `jp_term` 為主鍵 upsert，同一批文章重跑得到同一組列；已有建議的詞不再送模型（FR-010），重跑不會換掉建議。
- **IV. Explicit Budgets**：✅ 每次 run 的生成式呼叫數不變；已有建議與已駁回的詞不再送，送出的詞只會變少。偏離欄位只在偏離時出現，不撐輸出上限（研究 R4）。
  SC-002 的實際呼叫算進同一個 Gemini 預算，次數在片 1 轉 ready 前估、經維護者同意。
- **V. Single Responsibility**：✅ 詞根邏輯留在 `src/term_consistency.py`（`#281` 已建）；auto-kb 的收錄與佇列在 `scripts/auto_kb.py`；確認在新的 `scripts/kb_review.py`。不動 `src/analyzer.py`。
- **VI. Knowledge Base Integrity**：⚠️ 設計要改四句憲章（研究 R7）：「The auto-KB job ... MUST only write terms it can resolve with high confidence」、「Unknown terms MUST be written as `[[term]]` placeholders so they can be resolved by the auto-KB job」，
  Technology Constraints 的「auto-expanded by `scripts/auto_kb.py`」，以及 Operations & Deployment 的「Auto-generated KB entries are written by `scripts/auto_kb.py` after each weekly pipeline run」。改成：auto-kb 只提出建議，經維護者確認才進術語庫。
  方向跟原則相同（「Every term ... MUST have a verified, accurate mapping」變得做得到），但字句會跟行為不符，所以在片 2 同一個 PR 修訂：MINOR（2.3.2 → 2.4.0），附 Sync Impact Report，走 cold review。
- **Operations & Deployment**：✅ 片 2 的確認流程寫進 `quickstart.md`；「Set `auto_generated = false` for manually verified entries」照做：確認的詞以人工列寫入。
- **Layered Acceptance**：✅ 照驗收範圍分四片（下一節）；只有片 4 等真的 run。片 3 移出 `GNS-20261203-95z` 那一列並開讀回那一列（附 `due:`）。
  片 2 動到 `scripts/auto_kb.py` 的收錄路徑、片 3 動到 Worker，PR 內文要對憲章 I～VI 寫出符合（Compliance review）。

## Verification Arms

| id | arm, part by part | how, and who reads it |
|----|-------------------|-----------------------|
| FR-001 | test | `tests/unit/test_term_consistency.py`：含詞根、長的包短的只附長的、不含詞根 |
| FR-002 | test | 同上：人工詞根附第一句；空白、「EN 直查」、以 ⚠️／日期／【 開頭的不附；人工與自動對調的突變要紅 |
| FR-003 | test | 同上：自動詞根只有譯名 |
| FR-004 | test: 渲染; procedure text: 10 組的理由 | 測試鎖渲染；`CONFIRMED_EXCEPTIONS` 的 10 組對 `#281` 留言的表，片 1 reviewer 讀 |
| FR-005 | test: 解析與不入庫; measurement: 模型會不會寫 | `tests/unit/test_auto_kb_patching.py`：理由不進寫入的列與 `auto_kb_entries.json`；SC-002 |
| FR-006 | test | 三種與「附了 0 個詞根」的 log 句子，字面鎖住（`contracts/auto-kb-prompt.md`） |
| FR-007 | test | 新的 `tests/unit/test_auto_kb_review_queue.py`（假 client）：沒有 `knowledge_base` insert、建議的詞不修補、佇列 upsert；`tests/integration` 對本機新表；不發布的前後計數第八項 `kb_review_queue`、Supabase 的計數只認 service role key（`tests/unit/test_dry_run_counts.py`，已定 2026-12-22）；007 的 REVOKE 由同一支 migration 測試釘住字面，prod 的授權讀回寫進 PR（已定 2026-12-22） |
| FR-008 | test: 確認與駁回; procedure text: 確認步驟; measurement: SC-004 | 新的 `tests/unit/test_kb_review.py`、`tests/integration/test_kb_review.py`（本機 54331，已定 2026-12-22）；`quickstart.md` 片 2；片 4 讀回 |
| FR-009 | test | 新流程對 `knowledge_base` 零寫入（FR-007 那支）；`src/analyzer.py` 不改 |
| FR-010 | test | 已有建議、已駁回的詞不在送模型的清單；重跑不新增列 |
| FR-011 | test: 前端與 Worker; rendered sign-off | `npm test` 鎖 `renderTermPool` 讀端點的結果，與 Worker 端點的回應（`tests/js/`：import Worker 那支檔、`fetch` 換成假的，已定 2026-12-24）；merge 部署後 curl 讀回寫進片 3 PR；術語池截圖給維護者看 |
| FR-012 | test | log 句子字面鎖住（`contracts/review-queue.md`） |
| FR-013 | test | 片 1 的突變：拿掉例外、拿掉使用情境、對調人工與自動，各自讓一條測試紅；結果寫進片 1 PR |
| FR-015 | test | `tests/unit`：prompt 的白名單含「魔物」 |
| FR-016 | test: 規則字句; measurement: 模型照不照 | `tests/unit` 鎖 prompt 含這條規則；SC-002 的那一批加幾個全漢字技能名，看建議 |
| FR-014 | test: 確認時印文章; measurement: prod 執行 | `tests/unit/test_kb_review.py`：遷移來的列改了譯名（或駁回後再確認）時印出文章清單；prod 執行的筆數與文章清單寫在片 2 PR（`#285`，2026-12-23）。遷移選列的測試隨 `migrate` 子指令在片 3 拿掉（已定 2026-12-24，tasks T033） |
| SC-001 | measurement | 片 1：main 用 9 次 run 的待譯詞重放現在的術語庫，逐詞比對，數字寫進 PR |
| SC-002 | measurement | 片 1 轉 ready 前：同一批含詞根的詞實際呼叫至少 2 次（有、沒有詞根段各一組），三種數字逐次列出；先估次數、經維護者同意 |
| SC-003 | measurement | 片 4：片 2 上線後第一次排程的 auto-kb：log 的計數、`knowledge_base` 該 run 時段 0 筆新增、文章 0 筆被未確認的建議修補、術語池列得出新建議 |
| SC-004 | measurement | 片 4：第一次在 agent session 確認之後讀回術語庫、文章、術語池 |
| SC-005 | measurement; rendered sign-off | 片 3 部署後：切三個週次讀術語池，數量相同；截圖 |

## 切片（Layered Acceptance）

| 片 | 內容 | 驗收範圍 | 驗證 | 等真的 run |
|---|---|---|---|---|
| 1 | `#281`：詞根譯名、使用情境、例外與理由、偏離欄位、三態 log、白名單加「魔物」、技能名預設（FR-001～006、013、015、016） | 功能本身；輸出 | 單元測試；SC-001 重放；SC-002 不發布的實際呼叫 | 否 |
| 2 | 收錄前經人確認：佇列表、auto-kb 改寫佇列、確認腳本、上線遷移、憲章 2.4.0（FR-007～010、012、014） | 功能本身（含規則字句） | 單元與整合測試；憲章對需求審（cold review）；prod 套表後讀回、遷移的輸出 | 否 |
| 3 | 術語池不分週：Worker 端點、前端改讀端點（FR-011） | 功能本身 | `npm test`；部署後 curl；截圖簽核 | 否 |
| 4 | 讀回：第一次排程的 auto-kb、第一次確認、術語池（SC-003～005） | 讀回 | 讀指名的 run | 是 |

- 片 1 與片 2 的 merge 順序：片 2 先 merge，片 1 做好也等片 2（已定 2026-12-21）。片 1 的提示可能讓模型對原本會省略的詞變得有把握，片 2 上線前這些詞會被直接收錄。
  所以片 1 的三態 log 讀的是片 2 的「新建建議」，不是現行的 `newly_added`；`#281` 要在片 2 merge 之後更新到 `main` 再改。
- 片 2 上線的前後順序：prod 先套 migration 007 並讀回 → merge → 跑遷移腳本（R6 的 15 列）→ 讀回佇列與術語庫。merge 之後、遷移之前遇到排程的 auto-kb 也沒關係：那 15 列還在術語庫，照舊算已收錄。
- `GNS-20261203-95z` 在片 3 的 PR 移出（最後一個上線前驗得完的片），同一個 PR 用 `backlog.py add` 開讀回那一列（`due:` 寫片 3 merge 後第一次排程 auto-kb 的隔天）。

## Project Structure

### Documentation (this feature)

```text
specs/024-auto-kb-term-quality/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── auto-kb-prompt.md      # 片 1：詞根段的格式、偏離欄位、三態 log
│   ├── review-queue.md        # 片 2：佇列表、auto-kb 的寫法、確認腳本、遷移、log
│   └── term-pool-api.md       # 片 3：GET /api/term-pool
└── tasks.md
```

### Source Code (repository root)

```text
src/term_consistency.py               # 片 1：詞根段、使用情境、例外表（帶理由）、三態分類
scripts/auto_kb.py                    # 片 1：讀 notes 與 auto_generated、偏離欄位、三態 log；片 2：改寫佇列、不送已有建議的詞
scripts/kb_review.py                  # 片 2（新）：list／confirm／reject、上線遷移
supabase_migrations/007_kb_review_queue.sql   # 片 2（新）
scripts/setup_test_db.sh              # 片 2：FILES 加 007
.specify/memory/constitution.md       # 片 2：VI、Technology Constraints 與 Operations 的四句，2.4.0
workers/api/src/index.js              # 片 3：/api/term-pool
pages/shared/app.js                   # 片 3：renderTermPool 改讀端點
tests/unit/test_term_consistency.py, test_auto_kb_patching.py         # 片 1
tests/unit/test_auto_kb_review_queue.py, test_kb_review.py (新)       # 片 2
tests/integration/test_kb_review_queue.py (新)                        # 片 2
pages/shared 的 node --test                                           # 片 3
```

**Structure Decision**: 沿用既有的單一專案配置；詞根邏輯已在 `src/term_consistency.py`（`#281`），確認腳本放 `scripts/`，跟 `auto_kb.py` 同一層。

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| 憲章 VI、Technology Constraints 與 Operations 的四句要修訂 | 收錄前經人確認是已定的改動（2026-12-03），現行字句寫 auto-kb 直接寫入 | 不修訂就讓憲章跟行為不符；研究 R7 |
