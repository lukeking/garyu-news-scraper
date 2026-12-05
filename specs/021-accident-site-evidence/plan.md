# Implementation Plan: 事故現場的證據——A 軸先修穩，再從內文定位、接警政署逐案紀錄

**Branch**: `021-accident-site-evidence` | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md)
**Input**: Feature specification from `specs/021-accident-site-evidence/spec.md`

## Summary

三件事，照 spec 的優先序分片出貨：

1. **A 軸修穩（US1，`tz1`）**：改 `src/analyzer.py` 三軸指令的 A 軸段，讓放大機制只用來源寫到的工程條件，只寫到設施名稱不算工程資料，
   警方紀錄的保護性條件與不利條件分得開。用 018 的六組輸入在 `gemini-4-neon` 上重生成驗（SC-001）。這一片 merge 就上線，之後讀回正式週報（SC-005）。
2. **定位（US2）**：純函式從原文內文找出事故的路口或路段（規則式，附依據的原句），在 018 T041 那 21 篇事故上對人工判讀（SC-002）。
3. **比對（US3）**：讀警政署三份公開資料，把每個當事者一列併成一件，用日期、路名、車種、死傷比對，量對中率（SC-003）；
   對上的接成附語意的紀錄區塊，重生成看報告怎麼引用（SC-004）。

US2、US3 是在存下來的週報上跑的量測工具，不改正式週報（Clarifications 2026-12-01）。內文只用來定位與比對，不交給模型。

## Technical Context

**Language/Version**: Python 3（正式環境 3.11；本機 `.venv` 3.12）
**Primary Dependencies**: 既有的 `requests`、`beautifulsoup4`、`lxml`、`supabase`、`python-dotenv`；警政署資料用標準庫 `csv`、`zipfile`。不加新套件
**Storage**: Supabase 只讀（`hot_topic_reports`、`articles`）；原文 HTML 與警政署原始檔快取在本機 gitignored 的目錄；量測結果寫進 `specs/021-accident-site-evidence/evaluation.md`
**Testing**: `pytest tests/unit`（CI 的 `unit` job）；呼叫 Gemini 的重生成是手動量測，不進 CI
**Target Platform**: US1 的指令跑在 GitHub Actions 的交通週報；US2、US3 的工具在本機跑
**Project Type**: 資料管線（既有）＋ CLI 量測工具（新）
**Performance Goals**: 不設。抓原文每篇間隔 1 秒（同 11-08 的探針）
**Constraints**:
- Gemini 的月預算 NT$300 由 AI Studio 的 spend cap 執行，跟正式週報共用同一把 key（`docs/external-services.md`）。
  neon 的三軸每份平均 US$0.175、用滿輸出上限約 US$0.98（`experiments/model-quality-carbon-vs-neon/` README）。
  SC-001 跑一輪是 6 組 × 2 次＝12 次，一般約 US$2.1、最壞約 US$11.8；指令每改一版就要再跑一輪。指令有改時，最後一版另加範圍外的 7 份 × 2 次＝14 次（一般約 US$2.5、最壞約 US$13.7）。每批開跑前列範圍與估計，核可才跑（已定 2026-11-19）。
- 新聞全文不進 repo（repo 是 public）；警政署原始檔不進 repo（A2 月檔每月約 50 MB）。
**Scale/Scope**: 參考集 6 份三軸、21 篇事故；SC-001 的 4 篇 × 6 組；警政署 2026 即時 A1 約 1.9 MB、A2 月檔每月約 50 MB、114 年度 ZIP 43 MB

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

依 `.specify/memory/constitution.md` 2.3.1（2026-12-01 讀）：

| 原則 | 判定 | 依據 |
|---|---|---|
| I. Pipeline Integrity | 過 | 正式管線的階段順序不變；US1 只改 Analyze 的指令文字。US2、US3 不在管線裡，是離線的量測工具，每一條放棄的路徑印出原因（FR-006、FR-012）。 |
| II. Configuration over Code | 過 | 模型照舊從變數來；探針讀三軸那條路徑自己的變數（`GEMINI_MODEL_HOT_TOPIC`），不寫死。警政署資料的下載網址是量測工具的參數，不是管線的來源設定。 |
| III. Idempotency & Deduplication | 過 | 量測工具只讀資料庫，不寫 `articles`、不寫報告；快取是本機檔。 |
| IV. Explicit Budgets | 過，片 3 要補一列 | Gemini：每批重生成的次數是探針的參數（組數 × 次數），開跑前核費用。新外部服務：警政署開放資料（`opdadm.moi.gov.tw`），片 3 用之前先在 `docs/external-services.md` 加一列（免費、不用 key、下載量、間隔），並查 `robots.txt`。抓原文每篇間隔 1 秒，UA 沿用 `src/gn_resolver.py` 的 `_HEADERS`。 |
| V. Single Responsibility per Module | 過，有一項要記 | 新增 `src/accident_site.py`（定位、併件、比對、紀錄區塊，都是純函式），不屬於任何一個管線階段，記在 Complexity Tracking。 |
| VI. Knowledge Base Integrity | 過 | 不碰 FFXIV 與 `knowledge_base`。 |
| Layered Acceptance | 過 | 分片見下表；每片寫明驗收範圍、驗法、要不要等實跑。只有讀回那一片等正式週報。 |
| Operations & Deployment | 過 | 標準測試與不發布的入口都不變。 |
| Governance | 過 | 片 1 動 `src/analyzer.py`：PR 內文寫原則 I–III 的符合情形。每片的 PR 內文寫驗收範圍、驗法與結果。 |

### 分片（憲章「Layered Acceptance」）

| 片 | 內容 | 驗收範圍 | 驗法 | 等實跑 |
|---|---|---|---|---|
| 1 | US1：A 軸指令（FR-001～FR-004）；探針收進 repo；重播記下實際的模型 | 功能本身、輸出 | 指令文字對 FR-001～FR-003 審；`scripts/probe_a_axis.py` 重生成六組（SC-001），呼叫 Gemini | 否 |
| 2 | US2：定位（FR-005、FR-006） | 功能本身、輸出 | 單元測試（字面值）；21 篇參考集對人工判讀（SC-002），不呼叫 Gemini | 否 |
| 3 | US3：警政署資料併件與比對（FR-008、FR-009、FR-012） | 功能本身、輸出 | 單元測試（公開資料的幾列）；定位得到的事故量對中率（SC-003），不呼叫 Gemini | 否 |
| 4 | US3：紀錄區塊與欄位語意（FR-010、FR-011） | 功能本身、輸出 | 區塊文字對 FR-010、FR-011 審；對上的事故重生成（SC-004），呼叫 Gemini | 否 |
| 讀回 | SC-005 | 讀回 | 讀片 1 merge 之後第一份有事故熱點的交通週報 | 是 |

- 片 1 merge 就上線（只改指令，沒有正式環境的設定要設）。它的 PR 移出 `GNS-20261108-tz1`，並用 `backlog.py add` 開讀回那一列（日期的訂法見 research R8）。
- 片 2～4 不上線（FR-013）。`GNS-20261108-2zc` 在片 4 的 PR 移出，同一個 PR 開「接不接進正式週報」那一列，觸發是片 3 量到的對中率。
- 片 1 先做（順序已定 2026-11-09、2026-11-14）；片 2、3 不依賴片 1 的程式，片 4 依賴片 1（A 軸）與片 3（對上的事故）。

## Project Structure

### Documentation (this feature)

```text
specs/021-accident-site-evidence/
├── spec.md
├── plan.md              # 本檔
├── research.md          # R1～R8
├── data-model.md        # 事故、地點、警方紀錄、比對結果、量測紀錄
├── quickstart.md        # 各片怎麼跑、費用
├── contracts/
│   ├── probe-a-axis-cli.md       # 片 1、4 的重生成探針
│   ├── measure-cli.md            # 片 2、3 的量測工具
│   └── police-record-block.md    # 片 4 交給模型的紀錄區塊
├── evaluation.md        # 量測紀錄（片 1 起逐片寫）
├── reference-locations.json      # SC-002 的人工判讀（片 2）
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
src/analyzer.py                    # 片 1：HOT_TOPIC_PROMPT_TEMPLATE 的 A 軸段
src/accident_site.py               # 片 2～4（新）：定位、警方紀錄併件與比對、紀錄區塊
scripts/replay_report_review.py    # 片 1：重生成的結果記下那條路徑實際用的模型
scripts/probe_a_axis.py            # 片 1（新）：六組輸入的重生成探針，從 research 收進來
scripts/measure_accident_site.py   # 片 2、3（新）：存下來的週報 → 抓原文 → 定位 → 比對 → 量測紀錄
tests/unit/test_accident_site.py   # 片 2～4（新）
tests/unit/test_probe_a_axis.py    # 片 1（新）：探針的拒跑條件
tests/fixtures/accident_site/      # 片 2～4（新）：警政署公開資料的幾列、自己寫的定位短句（不放新聞全文）
docs/external-services.md          # 片 3：警政署開放資料一列
.gitignore                         # 片 2：快取目錄
```

**Structure Decision**: 沿用 018 的分法——純函式放 `src/`（先例 `src/report_review.py`），會碰網路、資料庫與檔案的 CLI 放 `scripts/`（先例 `scripts/replay_report_review.py`）。
探針從 `research/2026-11-08-intersection-data-probe/scripts/probe_prompt_ablation.py` 收進 `scripts/`：`tz1` 的小節寫明換模型之後要重跑，下一次還會用（research R2）。

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| 新模組 `src/accident_site.py`，不屬於任何一個管線階段（原則 V） | 定位、併件、比對、紀錄區塊要有單元測試，片 4 的探針與片 2、3 的量測工具都要用 | 寫在 `scripts/measure_accident_site.py` 裡：探針要另外 import 一支 CLI；放進 `src/analyzer.py`：它擁有 Analyze，這些東西在正式管線裡不跑（FR-013） |

設計完成後重看（2026-12-01）：沒有新增的違反項目。Phase 1 的設計沿用上表；片 3 補 `docs/external-services.md` 的那一列仍是待做，不是違反。
