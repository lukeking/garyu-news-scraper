# Implementation Plan: 政策彙整的選材判實質（GNS-007）

**Branch**: `022-policy-digest-relevance` | **Date**: 2026-12-14 | **Spec**: [spec.md](spec.md)
**Input**: Feature specification from `specs/022-policy-digest-relevance/spec.md`

## Summary

週報選「道安政策 · 彙整」的文章時，照 `contracts/inclusion-criteria.md` 對整個有效池（品質分數過下限的那些）判收或不收，只選判收的，最多 `max_articles` 篇，不補滿（FR-014）。
判斷分兩步：先只看標題，有疑慮的才附內文再判；最多 4 次生成式 AI 呼叫（FR-007，2026-12-31 改；片 2 做的是每個池一次的切題判斷，片 4 換掉）。抓不到內文的用標題加網頁簡介（FR-005）。
判斷失敗就退回現行選材（FR-006）。觸發篇數與消耗不變（FR-013）。上線前先用重播量離題數（SC-001、SC-002），再用新文章的盲測量收錄價值（SC-003，2026-12-31 改）。
方法的選擇與評分在 [research.md](research.md) R1。

## Technical Context

**Language/Version**: Python 3（CI 3.11，本機 `.venv` 3.14；f-string 不重用同一種引號）
**Primary Dependencies**: 既有的 `src/analyzer.py` `_call_gemini`（REST）、`supabase` client（重播唯讀）；不加新套件
**Storage**: Supabase `articles`（讀池、照舊消耗）；不改 schema
**Testing**: `pytest tests/unit`（CI `unit` job）；生成式 AI 的量測用量測腳本，核可後才跑，每項至少 2 次（FR-012）
**Target Platform**: GitHub Actions `weekly-traffic.yml`（正式）、`weekly-dry-run.yml`（不發布）
**Project Type**: 排程的資料管線（CLI 腳本＋套件）
**Performance Goals**: 每次週報多 2 次判斷、各可重送 1 次，最多 4 次生成式 AI 呼叫（每個有開判斷的觸發彙整；2026-12-31 改，片 2 已 merge 的程式還是 1 次）；池 50 篇左右（12-07 48、12-14 50）
**Constraints**: daily 不加生成式 AI 呼叫（FR-007）；週報的呼叫上限與預算記在 `docs/external-services.md`；Gemini 開跑前列範圍與估計、核可才跑（已定 2026-11-19）
**Scale/Scope**: 一個彙整類別（道安政策，匯流四類）；重播範圍 11-02～12-14 共 7 週（11-02 的 log 約 2027-01-31 過保留期）

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

照 `.specify/memory/constitution.md`（2.3.0）逐條。範本沒有預列的 gate。

| 條文 | 判定 | 依據 |
|---|---|---|
| I. Pipeline Integrity | PASS | 判斷在週報的 Analyze 階段之內、選材之前；失敗時 log 寫原因並退回現行選材（FR-006），不沉默 |
| II. Configuration over Code | PASS | 開不開判斷寫在 `category_digest.<類別>.relevance`（`PIPELINE_CONFIG_YML`，鏡像 `config/pipeline_config.example.yml`）；模型讀 `GEMINI_MODEL_RELEVANCE`，沒設退回 `GEMINI_MODEL_NAME`（它現在是不再使用的 `gemini-3.8-flash`，所以 T018 先設好並讀回 `GEMINI_MODEL_RELEVANCE` 才打開判斷） |
| III. Idempotency & Deduplication | PASS | 不改儲存；被排除的照常消耗（FR-013），重跑不改池的狀態 |
| IV. Explicit Budgets | PASS（有待辦） | 每個觸發彙整最多 2 次判斷、含重送最多 4 次呼叫（2026-12-31 改；片 2 時是 1 次），HTTP 重試沿用 `_call_gemini` 的上限；上限與估計寫進 `docs/external-services.md`（T026） |
| V. Single Responsibility | PASS | 生成式 AI 呼叫與回應解析在 `src/analyzer.py`；排除與取前 N 的純函數在 `src/topic_scoring.py`；接線在 `scripts/traffic_weekly_analysis.py`；抓內文沿用 `src/gn_resolver.py`（2026-12-31 加，有待辦：每篇已有 timeout 與間隔，整段的總時間上限在 T023 定） |
| VI. Knowledge Base Integrity | 不適用 | 交通，不碰 KB |
| Technology Constraints | PASS | 沿用既有的 LLM 供應者，不加服務 |
| Layered Acceptance | PASS | 下面「分片」照驗收範圍切；讀回自成一片，有自己的 BACKLOG 列與日期 |

Phase 1 之後重看：PASS，沒有新的違反（data-model 與 contracts 沒有新增儲存、服務或跨模組的抽象）。

## Verification Arms

| id | arm, part by part | how, and who reads it |
|----|-------------------|-----------------------|
| FR-001 | test：池重建的解析；measurement：每週池組成對回 log 的「池組成」行 | 單元測試（CI `unit`）；重建結果寫在 `evaluation.md`「SC-001」，main 讀 |
| FR-002 | procedure text：判讀紀錄的欄位與複核；measurement：每週彙總 | `baseline.jsonl` 與 `evaluation.md`；維護者複核離題與被排除的 |
| FR-003 | measurement：裁定集（`basis` 是標題或摘要的列）每列判 2 次；2026-12-31 起不另外呼叫，由 FR-014 一起判，離題數用 SC-002 量 | `evaluation.md`「FR-003 裁定集」是舊判斷的讀數；`evaluation.md`「SC-002」 |
| FR-004 | test：排除行與彙總行（0 也印）的格式 | 單元測試鎖格式（`contracts/relevance-judge.md` 的 log 行有讀者：週驗收） |
| FR-005 | test：沒有讀到正文的判斷在 log 標明 | 單元測試 |
| FR-006 | test：回應不合契約時重送 1 次；再不行或呼叫失敗時退回現行選材並印原因 | 單元測試 |
| FR-007 | test：每個觸發彙整最多 2 次判斷、含重送最多 4 次呼叫，daily 路徑 0 次；procedure text：上限與預算 | 單元測試；`docs/external-services.md` |
| FR-008 | test：沒開判斷的類別與熱點桶照舊 | 單元測試 |
| FR-009 | procedure text | `research.md` R7 與 BACKLOG `GNS-009` 那一列 |
| FR-010 | measurement | 三篇樣本各判 2 次：片 2 的讀數在 `evaluation.md`「FR-010 樣本」，新判準的寫進「SC-004」（T027） |
| FR-011 | procedure text | `baseline.jsonl` 的 commit 早於重播量測的 commit（git 歷史讀得到） |
| FR-012 | measurement | 每週重播 2 次，逐次列出，`evaluation.md`「SC-002」 |
| FR-013 | test：觸發篇數不變、被排除的照常消耗、一篇判收的都沒有時不生成也不消耗 | 單元測試 |
| FR-014 | test：prompt 的判準跟 `contracts/inclusion-criteria.md` 逐字相同、分兩步、有疑慮的附內文、只選判收的、不補滿；measurement：判得對不對用 SC-003 量 | 單元測試；`evaluation.md`「SC-003」 |
| SC-001 | measurement | 7 週的池逐篇判讀（11-02～12-07 已發布的 25 篇沿用 12-13 審閱；12-14 整池 50 篇新判），Gate 4 週 |
| SC-002 | measurement | 重播每週 2 次，離題數對基準 |
| SC-003 | measurement；test：每篇被排除的都有 FR-004 的行 | 2027-01-04 那一週的池抽 12 篇盲測，判準跑 2 次；單元測試 |
| SC-004 | measurement | 同 FR-010 |
| SC-005 | measurement | 讀回那一片：上線後連兩週的正式週報，照 SC-001 同一套判讀；第一週另外盲測 12 篇 |
| SC-006 | test：daily 0 次、週報每個觸發彙整 ≤ 4 次；measurement：讀回時讀 log 的呼叫次數 | 單元測試；讀回 |

## 分片（憲章「Layered Acceptance」）

| 片 | 內容 | 驗收範圍 | 用什麼驗 | 要等實跑嗎 |
|---|---|---|---|---|
| 0 規劃 | plan、research、GNS-009 那一列改寫 | 文字 | 對需求讀過一次 | 不用 |
| 1 基準 | 重播 7 週的池、逐篇判讀、維護者複核、`baseline.jsonl`（US1、FR-001、FR-002、FR-011、SC-001） | 輸出（重播存下來的輸入） | 重播＋複核 | 不用 |
| 2 判斷與選材 | 判斷呼叫、選材、log、退回、設定、預算紀錄（FR-003～FR-008、FR-013、SC-006 的單元那一半）；設定預設關閉 | 功能本身 | 單元測試 | 不用 |
| 3 重播量測與判準定案 | 7 週重播各 2 次與複核（T015～T017）；Gate 沒過之後回 plan 定的條文 | 輸出；文字 | 重播（生成式 AI，核可後才跑）；對需求讀過 | 不用 |
| 4 單一判準與上線 | 照 `contracts/inclusion-criteria.md` 分兩步判、基準加收錄價值那一欄、樣本、7 週重播、盲測（FR-005～FR-007、FR-010～FR-014、SC-002～SC-004）；都過才打開正式設定 | 功能本身；輸出＋資源 | 單元測試；重播與盲測（生成式 AI，核可後才跑） | 要等 2027-01-04 的週報池 |

片 2 的方法（R1）沒有量過。tasks 照這個順序排：先寫判斷的 prompt 與回應解析，接著用裁定集與三篇樣本量一次（約 6 次呼叫，核可後才跑），過了才接線；沒過就回 R1 比另外兩個做法。
| 5 讀回 | 上線後連兩週（SC-005、SC-006 的實跑那一半） | 讀回 | 讀那兩次正式週報 | 要 |

- 片 1 與片 2 互不依賴，可以並行；片 3 依賴兩者，片 4 依賴片 3。上線＝片 4 merge 並把正式設定打開（`PIPELINE_CONFIG_YML` 與鏡像同步、讀回比對）。
- `GNS-007` 那一列在片 4 的 PR 移出，同一個 PR 用 `backlog.py add` 開讀回那一列（`due:` 上線後第二次週報的週四）；片 1～片 3 的 PR 內文寫明那一列為什麼還在。
- 片 3 的生成式 AI 呼叫量與費用估計在 research R4；開跑前照例列範圍與估計，核可才跑。

## 回 plan（2026-12-26 提案；標「已定」的已經核可）

T018 的 Gate 沒過（`evaluation.md`「SC-003」），照 `tasks.md` 帶數字回 plan；2026-12-26 又多了 FR-014（`spec.md` Clarifications「複核時多出來的第二個條件」）；同一天複核在第五段之後停下，判法記成三步（`spec.md` Clarifications「複核停下之後」）。下面除了標「已定」的都是提案，核可之後才改上面各節與 `tasks.md`。

- 兩個條件分兩欄記（已定 2026-12-26）：FR-003 的判定與 `relevance-rulings.jsonl` 的裁定不動，基準與裁定集各多一欄記收錄價值（收、不收與理由）。欄位怎麼命名，以及 2026-12-25 寫進 `baseline-revisions.jsonl` 的 37 列怎麼搬到新的一欄，是 T025：主體是交通的 32 列搬到 `inclusion-rulings.jsonl`，5 列留在離題（`spec.md` SC-002）。
- 拿掉獨立的切題判斷，由收錄價值的判準一起判；每次週報最多 2 次判斷、回應不是 JSON 時各重送 1 次，最多 4 次呼叫（已定 2026-12-31，`spec.md` Clarifications「回 plan 逐項談定」）。片 2 已經 merge 的切題判斷（`src/analyzer.py` 的 prompt 與輸入、`contracts/relevance-judge.md`）跟著改，拆成 T022～T029。原提案是同一次呼叫多回一個答案、上限不變，三步的第一步只能看標題，兩個判斷的輸入不同，所以不用。模型至少用 `gemini-helium`，不用 `gemini-3.8-flash`（已定 2026-12-31）。
- 複核：T017 的 38 列與抽樣的 20 列對一次各自答的是哪一個問題。前五段的 94 列記進新的一欄、標明當時看的是標題、摘要還是內文，不拿來算分，也不當例子（已定 2026-12-31，`spec.md` Clarifications「回 plan 逐項談定」）。剩下的 34 列不照逐列給答案的做法判（傾向，未定案，2026-12-26），拿來量下一條；2026-12-27 用三步量完，判定記進收錄價值那一欄（已定 2026-12-27）。
- 量三步各佔多少（下一步，已定 2026-12-26）。量法是提案：用沒有判過的 34 列，第 1 步只給標題，回要、不要或有疑慮，一次十幾列，不分組、不對照以前的判定；有疑慮的才給內文（既有的摘要與另外抓的全文分開記，兩者對機器的成本不同），抓不到內文的標明，回要、不要或決定不了。要的數字：第 1 步有疑慮的比例、看了內文還決定不了的比例、有疑慮而沒有內文時決定得了的比例。34 列只看得出大概，定不了精確的門檻。這 34 列都是基準判切題、在量測母體裡的列；其中 12-07 那一週的 18 列在 2026-12-26 貼過 agent 的分組與理由，量的時候跟 12-14 那一週的 16 列分開記。2026-12-27 照這個量法量完，讀數在 `evaluation.md`「三步量測（2026-12-27）」。
- 有了比例之後（2026-12-27，`spec.md` Clarifications「三步量測之後」）。已定：機器照同樣三步走（先只看標題判要、不要、有疑慮，有疑慮的才抓內文再判；正文抓不抓得到是既有的限制，BACKLOG `GNS-20261005-24s`）；決定不了的列（有疑慮又抓不到內文，或看了內文還決定不了）不放進彙整。驗收用新文章的盲測，每篇都算分，12 篇兩次都最多錯 2 篇才過（已定 2026-12-31，`spec.md` 同一節）。FR-014 的字句、SC-002 與 SC-003 已經跟著改進 `spec.md`（2026-12-31）。
- 抓不到內文、內容在圖裡的文章怎麼判：已定 2026-12-31（`spec.md` Clarifications「回 plan 逐項談定」）。抓不到內文的用標題加網頁簡介判，還有疑慮就不放；圖不另外讀，所以三步在機器上不多一種呼叫。
- 熱度的角色與篇數：已定 2026-12-31（同一節）。由收錄價值的判準自己扮演，不另外加分數；收幾篇算幾篇，25 只當上限。選材的「取前 N」與 2026-12-25 留下的「池裡切題不滿 25 篇的週」跟著這一條改。
- 量測重跑：7 週重播用新的判準與模型重跑（SC-002），加上三篇樣本（SC-004）與 01-04 的盲測（SC-003）；生成式 AI，開跑前列範圍與估計，核可才跑。裁定集（FR-003 的 74 列）要不要重跑未定；量測腳本的裁定集模式問的是切題或離題，跟舊的判斷一起在 T025 拿掉，要重跑時再照新的判斷寫。
- SC（已定 2026-12-31，已改進 `spec.md`）：SC-002 只算離題，2026-12-25 改判的 37 篇裡主體是交通的改記成收錄價值的「不收」；SC-003 換成盲測，不設階梯，也不加防呆（`spec.md` SC-003 寫了它驗不出什麼）。原提案是兩個條件各算一次、FR-014 另訂階梯。`baseline-revisions.jsonl` 那 37 列怎麼搬到新的一欄、量測腳本怎麼讀，是 T025。
- 分片（已定 2026-12-31）：`#296` 收成「重播量測與判準定案」先出，不含上線；程式改寫、量測與上線另開 `022-criteria`（上面「分片」、`tasks.md` 片 4）。
- 2026-12-25 量測留下的四件也在這次一起處理：判斷兩次結果不一致、回應不是 JSON 的呼叫、要看全文才判得了的誤殺、池裡切題不滿 25 篇的週（`evaluation.md`「SC-002」「SC-003」）。

## Project Structure

### Documentation (this feature)

```text
specs/022-policy-digest-relevance/
├── spec.md
├── relevance-rulings.jsonl   # 12-13 的逐篇裁定（固定測試輸入）
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── inclusion-criteria.md # 收錄判準（2026-12-31 加，FR-014）
│   └── relevance-judge.md    # 判斷呼叫的回應契約與 log 行
├── baseline.jsonl            # 片 1：7 週的池逐篇判定（切題、離題）
├── baseline-revisions.jsonl  # 改判，讀基準的先套用
├── inclusion-rulings.jsonl   # 片 4：收錄價值（收、不收），只記錄、不拿來算分
├── evaluation.md             # 片 1、片 3 的讀數
└── tasks.md                  # /speckit-tasks
```

### Source Code (repository root)

```text
src/
├── analyzer.py               # 新增：判斷呼叫的 prompt、呼叫、回應解析（GEMINI_MODEL_RELEVANCE）
├── topic_scoring.py          # 新增：排除離題後取前 N 的純函數；select_digest_pool 簽名不變
└── pipeline_config.py        # 驗證 category_digest.<類別>.relevance
scripts/
├── traffic_weekly_analysis.py  # 接線：觸發判定之後、生成之前；log 行；退回
├── replay_digest_pool.py       # 片 1：輸出池的逐篇清單（標題、連結、摘要長度、是否只有標題）
└── measure_digest_relevance.py # 片 3：裁定集與重播的量測（真的進入點、替換 Gemini 以外的邊界）
config/pipeline_config.example.yml
.github/workflows/weekly-traffic.yml   # env 加 GEMINI_MODEL_RELEVANCE
.github/workflows/weekly-dry-run.yml   # 同上
docs/external-services.md
tests/unit/
├── test_digest_relevance_select.py
└── test_digest_relevance_judge.py
```

**Structure Decision**: 沿用既有的單一專案結構。反向依賴：`select_digest_pool` 被 `scripts/replay_digest_pool.py`（3 處）與 `scripts/traffic_weekly_analysis.py` 呼叫，簽名不改；
`analyze_category_digest` 被 `scripts/replay_report_review.py` 與週報呼叫，不改；不發布的跑法（`run_mode`）：`dry-input` 在生成式 AI 之前停，`dry-full` 會呼叫判斷、算進它印的呼叫次數。

## Complexity Tracking

沒有要說明的違反。
