# Tasks: 政策彙整的選材判實質（GNS-007）

**Input**: `specs/022-policy-digest-relevance/`（spec.md、plan.md、research.md、data-model.md、contracts/、quickstart.md、relevance-rulings.jsonl）
**Tests**: 照 plan「Verification Arms」，判斷、選材、log 行、退回、量測腳本都有單元測試；生成式 AI 的部分是量測，核可後才跑。

> Markers: [ ] not started · [-] implemented, awaiting review · [X] reviewed + verified (verification-only task: main-verified)

## Format: `[ID] [P?] [Story] [Req] Description`

- 三態：`[ ]` → `[-]` 實作完、等審 → `[X]` 審過且 main 複驗。驗證型 task（只跑既有入口、只寫紀錄）從 `[ ]` 直接翻 `[X]`；途中改了程式或設定就是實作，照常送審。
- 標 `[user]` 的要維護者本人：核可生成式 AI 的範圍與估計、複核判定、核可改正式設定。

## 分片與 PR（憲章「Layered Acceptance」，plan「分片」）

| PR 分支 | 片 | tasks | 驗收範圍 | 用什麼驗 | 要等實跑嗎 |
|---|---|---|---|---|---|
| `022-policy-digest-relevance` | 0 規劃、1 基準 | 規劃文件、T001～T005、T019 | 文字；輸出（重播存下來的輸入） | 對需求讀過；重播＋複核 | 不用 |
| `022-judge` | 2 判斷與選材 | T006～T014 | 功能本身 | 單元測試；T009 的量測 | 不用 |
| `022-replay` | 3 重播量測與判準定案 | T015～T017、回 plan 的條文 | 輸出；文字 | 重播（生成式 AI）；對需求讀過 | 不用 |
| `022-criteria` | 4 單一判準與上線 | T018、T020、T022～T029 | 功能本身；輸出＋資源 | 單元測試；重播與盲測（生成式 AI） | 要等 2027-01-04 的週報池 |
| `022-readback` | 讀回 | T021 | 讀回 | 上線後連兩次正式週報 | 要 |

片 1 與片 2 沒有程式上的依賴，但 `tasks.md` 在片 1 merge 之前只在這條分支上：片 2 的分支從這條分支的 tip 切，標記翻在片 2 的分支，等片 1 merge 之後合 `origin/main` 再開 PR（021 的片是依序出的，沒有並行的先例）。片 3 依賴兩者。片 3 的 Gate 沒過（`evaluation.md`「SC-003」），上線移到片 4（已定 2026-12-31）。`GNS-007` 那一列在片 4 的 PR 移出，同一個 PR 開讀回那一列；片 1～片 3 的 PR 內文寫明那一列為什麼還在。

---

## Phase 1: Setup

沒有。分支合進 `origin/main` 是開 PR 的例行步驟，不列 task。

---

## Phase 2: Foundational

沒有。片 1 與片 2 不共用新的程式。

---

## Phase 3: User Story 1 - 量現在的離題率（Priority: P1）🎯 MVP

**Goal**: 7 週（11-02～12-14）的政策池逐篇判讀，得到每週「選進的幾篇離題」與「池裡幾篇離題」的基準。
**Independent Test**: 不動正式管線；`baseline.jsonl` 與 `evaluation.md`「SC-001」讀得到 7 週、每篇一列，離題的都有複核。

- [X] T001 [US1] [FR-001] `scripts/replay_digest_pool.py` 加一個輸出模式，逐篇列出池裡的文章（週、run、標題、連結、摘要長度、是否只有標題、當時有沒有被選進）；先寫 `tests/unit/test_replay_digest_pool_list.py`（log 片段＋假的資料庫回應）：池組成對得回 log 的「池組成」行、選進的那幾篇有標記、只有標題照 `_is_title_only_article` 判
- [X] T002 [US1] [FR-001] 驗證型（2026-12-14，7 週都重建得出來、三條自檢都相同，`evaluation.md`「SC-001」）：對 11-02、11-09、11-16（`weekly.yml`）與 11-23、11-30、12-07、12-14（`weekly-traffic.yml`，12-14 是 run `49275324052`）各跑一次 T001 的模式（唯讀），逐週對 log 的「池組成」行；run id、池大小與比對結果寫進 `specs/022-policy-digest-relevance/evaluation.md`「SC-001」。重建不了的週寫明原因，不拼湊
- [X] T003 [US1] [FR-002, FR-003, FR-005] 驗證型（2026-12-14，315 列，要複核的離題 46 篇，做法在 `evaluation.md`「新判的那一半」）：寫 `specs/022-policy-digest-relevance/baseline.jsonl`（欄位照 `data-model.md`）。選進的、在 `relevance-rulings.jsonl` 裡的照裁定（`judged_by: 裁定`）；11-02～12-07 選進的其餘篇沿用 12-13 審閱的判讀（`judged_by: 審閱`，從本機 `~/.agents/evidence/garyu-news-scraper/policy-review-20261213/` 讀，只寫公開欄位）；池裡沒被選進的與 12-14 整池由 agent 照 FR-003 逐篇判（`judged_by: agent`），只有標題的照標題判（FR-005）
- [X] T004 [US1] [FR-002, SC-001] 驗證型、`[user]`（2026-12-14，46 篇全同意；c7 改判離題，`baseline-revisions.jsonl`）：維護者複核 T003 每一篇 `judged_by: agent` 且判為離題的；結果寫進 `baseline.jsonl` 那一列的 `reviewed`，改判另記原判、新判與理由
- [X] T005 [US1] [FR-011, SC-001] 驗證型（2026-12-14，7 週完整，選進的離題 30/175，`evaluation.md`「逐週彙總」）：逐週彙總（選進的離題篇數、池裡離題篇數、只有標題的篇數）寫進 `evaluation.md`「SC-001」，Gate 是至少 4 週有完整紀錄；`baseline.jsonl` 在 T016 之前 commit

**Checkpoint**: 基準完成，片 1 的 PR 可以轉 ready。

---

## Phase 4: User Story 2 - 選材不選離題稿（Priority: P1）

**Goal**: 週報選政策彙整時，只選照判準判收的，不補滿（2026-12-31 改；片 2 做的是排除離題、從切題的補滿）；每篇被排除的都在 log 留行；判斷失敗退回現行選材。
**Independent Test**: 用 US1 的重播輸入跑新選材，逐週比基準（T016），不需要等週報。

### 片 2：判斷與選材（`022-judge`）

- [X] T006 [US2] [FR-003, FR-005, FR-006] 先寫測試 `tests/unit/test_digest_relevance_judge.py`：prompt 的輸入編號 `1..N`、摘要截 400 字、只有標題的標明、prompt 帶 FR-003 的判準文字但不帶裁定集的文章；回應解析照 `contracts/relevance-judge.md`，合格的一案，缺號、重號、多出的號、別的判定值、空原因、不是 JSON 各一案，不合格回 `None` 與原因
- [X] T007 [US2] [FR-003, FR-005, FR-006, FR-007] 在 `src/analyzer.py` 實作判斷呼叫：經 `_call_gemini`（呼叫次數算進 `get_call_counts`）、模型讀 `GEMINI_MODEL_RELEVANCE`（沒設退回 `GEMINI_MODEL_NAME`）並印模型尾段那一行、回應照契約解析；讓 T006 全過
- [X] T008 [US2] [FR-003, FR-010] `scripts/measure_digest_relevance.py` 的裁定集模式：讀 `relevance-rulings.jsonl` 裡 `basis` 是標題或摘要的列與 FR-010 的三篇樣本，用 T007 的真入口判（只替換資料來源，不改寫判斷邏輯），每次印跟裁定不一致的列（分標題、摘要）、彙總、模型尾段那一行，以及判斷有沒有執行（退回的那一次標成沒有執行）；文章的標題與摘要從資料庫唯讀照連結讀。三篇樣本：07-27 週報政策彙整裡的食安會報那篇（`https://news.google.com/rss/articles/CBMib0FVX3lxTE5GaXVJMzZrbzRHS3NFQzVHM3Rsb0ljdC1KSHNwc1BDMm9XUEhJTC1EWHNDTkF6bFpjcVBKcllVTGctWWNOZ1A0U0YzdHE0WDRBVkV1d2ozMEJBXzYyN2tSN0NrRDZMWDZRVlVTVThDcw?oc=5`；同一個標題 08-10 另有一個連結，不用那個）、11-02 彙整裡的 `https://n.yam.com/Article/20261026249515`、`https://www.storm.mg/lifestyle/11148634`。先寫 `tests/unit/test_measure_digest_relevance.py`（假的判斷回應）：不一致的列被列出、`basis` 是全文的不送判、彙總數字對
- [X] T009 [US2] [FR-003, FR-010, SC-004] 驗證型、`[user]` 開跑前核可範圍與估計（約 6 次呼叫，`research.md` R4）：開跑前寫明量測用的模型（`research.md` R8：沒設 `GEMINI_MODEL_RELEVANCE` 就是正式的 `GEMINI_MODEL_NAME`，開跑前讀回正式的值）與裁定集的通過條件，經維護者核可（通過條件提案：切題裁定判成離題 0 列，對 SC-003 的 L1；離題裁定判成切題的逐列看，決定改判準文字還是回 R1）。跑 T008 的裁定集模式 2 次，判斷沒有執行的那一次不算、重跑；逐次列出不一致的列與模型行，寫進 `evaluation.md`「FR-003 裁定集」「FR-010 樣本」。三篇樣本兩次都要對（SC-004）
- [X] T010 [P] [US2] [FR-003, FR-005, FR-013] 先寫測試 `tests/unit/test_digest_relevance_select.py`：排除離題、從切題的照分數補到 `max_articles`、不拿離題的補滿、切題的不足時只選切題的、觸發篇數不變、只依標題的判定帶標示
- [X] T011 [US2] [FR-003, FR-013] 在 `src/topic_scoring.py` 實作排除與取前 N 的純函數（不改 `select_digest_pool` 的簽名，`research.md` R3）；讓 T010 全過
- [X] T012 [US2] [FR-004, FR-005, FR-006, FR-007, FR-008, FR-013, SC-003, SC-006] 先寫測試 `tests/unit/test_digest_relevance_weekly.py`（跑 `scripts/traffic_weekly_analysis.py` 的真入口，只替換判斷呼叫與資料庫）：log 行照契約（彙總行 0 也印、每篇被排除一行、只依標題的標明）；判斷失敗與回應不合契約時印原因並照現行選材；沒開判斷的類別與熱點桶照舊、不印任何一行；每個觸發彙整最多 1 次判斷呼叫；`dry-input` 0 次、`dry-full` 印的呼叫次數含判斷；判斷只從週報入口與量測腳本呼叫（測試掃 `src/`、`scripts/` 的呼叫點，daily 因此 0 次）；被排除的照常消耗；切題的只剩只有標題或一篇不剩時不生成、不消耗
- [X] T013 [US2] [FR-004, FR-006, FR-007, FR-008, FR-013] 實作接線：`scripts/traffic_weekly_analysis.py`（觸發判定之後、`run_mode.DRY_INPUT` 停下的那一段之後、生成之前）、`.github/workflows/weekly-traffic.yml` 與 `.github/workflows/weekly-dry-run.yml` 分析那一步的 `env:` 加 `GEMINI_MODEL_RELEVANCE: ${{ vars.GEMINI_MODEL_RELEVANCE }}`（同 `GEMINI_MODEL_DIGEST`）、`src/pipeline_config.py` 驗證 `category_digest.<類別>.relevance`（布林，預設 false）、`config/pipeline_config.example.yml` 寫上這個鍵（`false`）；讓 T012 全過
- [X] T014 [US2] [FR-007, SC-006] `docs/external-services.md` 的 Gemini 那一列：判斷呼叫的上限（每個開了判斷的觸發彙整 1 次）、模型變數、T009 讀到的用量

### 片 3：重播量測與判準定案（`022-replay`）

- [X] T015 [US2] [FR-005, FR-012] `scripts/measure_digest_relevance.py` 的重播模式：讀 T002 那 7 週的池，跑 T011 的選材與 T007 的判斷（真入口）。池的成員照 `baseline.jsonl` 那一週的列、文章從資料庫唯讀照連結讀，不從 Actions 的 log 重建（已定 2026-12-25：log 過保留期之後還能重跑，成員 T002 已對過 log）；呼叫判斷之前先對現行選材選出的跟基準記的「當時選進」相同，對不上就不跑。對 `baseline.jsonl`（套用 `baseline-revisions.jsonl`）算每週選進的離題篇數與誤殺（被排除、基準是切題），只依標題判的分開列；每一週每一次都記判斷有沒有執行與模型行，退回現行選材的那一次不算數（不然誤殺會是 0、SC-003 空過）。先在 `tests/unit/test_measure_digest_relevance.py` 加案例（假的判斷回應）：離題數、誤殺數與只依標題的分列對、判斷退回的那一次標成沒有執行
- [X] T016 [US2] [FR-005, FR-012, SC-002, SC-003] 驗證型、`[user]` 開跑前核可範圍與估計（約 14 次呼叫）：模型同 T009（開跑前讀回）。跑 T015 的重播模式，每週 2 次，判斷沒有執行的那一次重跑；逐次列出，寫進 `evaluation.md`「SC-002」「SC-003」
- [X] T017 [US2] [FR-002, SC-003] 驗證型、`[user]`：維護者複核 T016 每一篇被排除的；複核後的判定照 FR-011 另記在 `evaluation.md`「SC-003」，SC 用複核後的計算

### 片 4：單一判準與上線（`022-criteria`，2026-12-31 加）

T018 的 Gate 沒過、回 plan 之後定的做法（`spec.md` Clarifications「回 plan 逐項談定」）：拿掉獨立的切題判斷，照 `contracts/inclusion-criteria.md` 分兩步判收或不收。

- [X] T022 [US2] [FR-005, FR-006, FR-007, FR-014] 先寫測試：判斷在新檔 `tests/unit/test_digest_inclusion_judge.py`，抓內文加進 `tests/unit/test_gn_resolver.py`。照 `contracts/relevance-judge.md`：prompt 裡的判準跟 `contracts/inclusion-criteria.md` 的「尺」逐字相同；第一步只送標題；第二步只送有疑慮的，附內文、簡介或都沒有，沒有有疑慮的就不呼叫；第二步還是有疑慮的照樣回 `有疑慮`；回應不合契約時重送 1 次、再不行回 `None` 與原因；一次最多 4 次呼叫；時間上限。log 行的格式全部鎖住（週驗收會讀）：第二步沒呼叫、有疑慮沒選進的跟判不收的分得開、重送、抓內文失敗、到了抓內文的總時間上限而沒去抓，各有自己的一行
- [X] T023 [US2] [FR-005, FR-006, FR-007, FR-014] 實作：`src/analyzer.py` 的 `judge_digest_inclusion`、`src/gn_resolver.py` 的 `fetch_article_bodies`，讓 T022 全過。模型讀 `GEMINI_MODEL_RELEVANCE`；輸出上限讀 `GEMINI_RELEVANCE_MAX_OUTPUT_TOKENS`，先用 65536（`gemini-helium` 單次的預設與上限），T027 的第一次呼叫之後看實際長度再定。舊的 `judge_digest_relevance` 先留著給量測腳本用，T025 換過去之後刪。12-28 的實驗用的是瀏覽器 UA，正式的 UA（`#212`）抓不到的比例可能不同，實作完用 12-28 那一池量一次
- [X] T024 [US2] [FR-004, FR-005, FR-006, FR-013, FR-014] 先改測試再改實作：`src/topic_scoring.py` 加只選判收的、不補滿的純函數，`scripts/traffic_weekly_analysis.py` 改接新的判斷與 log 行（沒有任何一篇判收時不生成、池不消耗），`.github/workflows/weekly-traffic.yml` 與 `weekly-dry-run.yml` 傳 `GEMINI_RELEVANCE_MAX_OUTPUT_TOKENS`，`config/pipeline_config.example.yml` 的註解跟著改
- [X] T025 [US2] [FR-010, FR-011, FR-012, SC-002, SC-004] 收錄價值分開記：新檔 `inclusion-rulings.jsonl`（欄位見 `data-model.md`），收 128 篇複核與三步的 128 列，以及 2026-12-25 改判離題、主體其實是交通的 32 列（從 `baseline-revisions.jsonl` 搬走；離題的 5 列留著），搬完之後當時選進的離題是 4、2、5、7、4、6、6。`scripts/measure_digest_relevance.py` 先改測試再改實作：`replay` 改用 `judge_digest_inclusion` 與 `select_included`，每週印選進的離題（只算 FR-003）、判收篇數與逐篇的判定；裁定集模式換成只判 FR-010 三篇的 `samples`；加 `pool <檔>`，判一份 `replay_digest_pool.py --list` 產生的池（T029 的盲測用）。換過去之後刪掉舊的 `judge_digest_relevance`、`select_on_topic` 與只測它們的測試
- [X] T026 [US2] [FR-007, SC-006] `docs/dry-run.md` 與 `src/pipeline_config.py` 裡還寫「相關性判斷」的地方改字；`docs/external-services.md` 的 Gemini 那一列：上限改成每個開了判斷的觸發彙整 2 次判斷、各可重送 1 次，模型與輸出上限的變數，T028 讀到的用量
- [X] T027 [US2] [FR-010, SC-004] 驗證型、`[user]` 開跑前核可範圍與費用：三篇樣本用真入口各判 2 次。這是 `gemini-helium` 第一次計費的呼叫：先跑 1 次，讀實際花費與輸出長度，定下 T023 的輸出上限，再放其餘。寫進 `evaluation.md`（新增「SC-004」一節）；記下模型行，跟 T018 要設進 production 的相同
- [X] T028 [US2] [FR-012, SC-002] 驗證型、`[user]` 開跑前核可範圍與費用（用 T027 讀到的每次花費估）：先跑 1 週 1 次對過花費，再放其餘；7 週各 2 次，模型行跟 T027 的相同，逐次列出選進的離題與判收篇數，寫進 `evaluation.md`「SC-002」
- [ ] T029 [US2] [FR-014, SC-003] 驗證型、`[user]`：2027-01-04 那一週的池用真入口跑 2 次，抽 12 篇（抽法與種子在跑之前寫死：`quickstart.md`「盲測的抽法」，2027-01-02），每篇附內文重點（逐篇對過原文）、不寫模型的答案給維護者判；每一次都最多錯 2 篇才過（SC-003）；模型行跟 T027 的相同，寫進 `evaluation.md`「SC-003」；抽到的文章裡有沒有民意代表質詢、記者會或選舉新聞，一併寫明，做完請維護者定這一類怎麼算（`spec.md` Clarifications，已定 2027-01-01）
- [ ] T018 [US2] [SC-002, SC-003, SC-004] `[user]` 核可之後上線：正式的 `PIPELINE_CONFIG_YML` 把道安政策的 `relevance` 設成 true、`config/pipeline_config.example.yml` 同步，`GEMINI_MODEL_RELEVANCE` 與判斷的輸出上限先設進 production、`gh variable get` 讀回，跟 T027～T029 量的模型相同才打開 `relevance`；`backlog.py remove specs/BACKLOG.md GNS-007`、`backlog.py add` 開讀回那一列（`due:` 上線後第二次交通週報那週的週四）；上線那一週的交通驗收變動檔（023 切換後是 `routines/weekly-verify/FOCUS-traffic.md`）指向 `contracts/inclusion-criteria.md`、FR-003 與 `relevance-rulings.jsonl`。請核可時附上 T028 逐週的判收篇數（SC-003 驗不出判準是不是太密），並一起定判斷的輸出上限（T027 的三篇推不出來；照 T028 提案維持 65,536，單次最大 12,525）。SC-002、SC-003、SC-004 任何一條沒過就不上線，帶數字回 plan

---

## Phase 5: User Story 3 - 決定 GNS-009 的去向（Priority: P3）

- [X] T019 [US3] [FR-009] GNS-009 的處置與依據寫在 `research.md` R7，`specs/BACKLOG.md` 那一列照處置改了重開條件（規劃階段完成，`51fb07c`；另排，已定 2026-12-14）

---

## Phase 6: Polish & Cross-Cutting Concerns

- [ ] T020 驗證型：片 4 的 PR 轉 ready 前跑 spec-wide review（`speckit-implement` step 9a），矩陣與 GAP 的處置寫進那個 PR 的 `## 審核`，接受的 GAP 照 021 的做法記在 `specs/022-policy-digest-relevance/signoff.md`

---

## Phase 7: Post-merge read-back（上線之後）

- [ ] T021 [SC-005, SC-006] 驗證型：上線後連兩次正式交通週報（上線後的第一、第二個週一起跑；日期由 T018 開的那一列的 `due:` 帶），先確認那兩次 run 存在，讀政策彙整的選材：選進的離題篇數（照 SC-001 同一套判讀）、判斷呼叫次數與模型行；第一次的池另外抽 12 篇盲測，拿正式那一次的判定算；寫進 `evaluation.md`「SC-005」，讀回的 PR 移出 T018 開的那一列

---

## Dependencies & Execution Order

- US1：T001 → T002 → T003 → T004 → T005。
- US2 片 2：T006 → T007 → T008 → T009（核可後）；T010 → T011；T011 與 T009 都完成之後 T012 → T013 → T014。
- US2 片 3：T005 與 T014 都完成之後，T015 → T016 → T017。
- US2 片 4：T022 → T023 → T024；T025 在 T023 之後；T027 在 T024 之後；T028 在 T025、T027 之後；T029 在 T027 之後，而且 2027-01-04 的交通週報要先跑完；T026 在 T028 之後；T018 在 T026、T027、T028、T029 都完成之後；T020 在片 4 的 PR 轉 ready 之前。
- T021 在上線之後。

### Parallel Opportunities

- 片 1（T001～T005）與片 2（T006～T014）沒有程式上的依賴，可以分兩條分支並行；片 2 的分支怎麼切見上面「分片與 PR」。
- T010～T011 與 T006～T009 不同檔、互不依賴。

## Review units

### Unit 1: 池的逐篇清單

- Tasks: T001
- Outcome: 重播腳本逐篇列出池，池組成對得回 log
- Prerequisites: 既有的 `replay_digest_pool.py` 重建池
- Verification: `tests/unit/test_replay_digest_pool_list.py`；故意改壞（漏標選進、只有標題判錯）要紅
- Review: `scripts/replay_digest_pool.py`、`tests/unit/test_replay_digest_pool_list.py`
- Merge or split: 工具本身自成一個可驗的結果；用它跑出來的紀錄是 Unit 2
- Unchecked assumptions: none

### Unit 2: 基準紀錄（verification-only）

- Tasks: T002、T003、T004、T005
- Outcome: 7 週的 `baseline.jsonl` 與 `evaluation.md`「SC-001」，離題的都有複核
- Prerequisites: Unit 1
- Verification: 每週池組成對 log；判讀與複核只寫紀錄
- Review: `specs/022-policy-digest-relevance/baseline.jsonl`、`evaluation.md`
- Merge or split: 同一份基準的產生、複核、彙總
- Unchecked assumptions: none

### Unit 3: 判斷呼叫與回應解析

- Tasks: T006、T007
- Outcome: 照契約組 prompt、解析回應，不合格回 `None` 與原因
- Prerequisites: 既有的 `_call_gemini`
- Verification: `tests/unit/test_digest_relevance_judge.py`；契約的每一條各有一個改壞就紅的案例
- Review: `src/analyzer.py`、`tests/unit/test_digest_relevance_judge.py`、`contracts/relevance-judge.md`
- Merge or split: 測試與實作是同一個結果；量測腳本（Unit 4）呼叫它
- Unchecked assumptions: none

### Unit 4: 量測腳本的裁定集模式

- Tasks: T008
- Outcome: 用真入口判裁定集與三篇樣本，列出不一致
- Prerequisites: Unit 3
- Verification: `tests/unit/test_measure_digest_relevance.py`；拿掉不一致的列出或拿掉全文排除各要紅
- Review: `scripts/measure_digest_relevance.py`、`tests/unit/test_measure_digest_relevance.py`
- Merge or split: 是程式，要審；跑它的量測是 Unit 5
- Unchecked assumptions: none

### Unit 5: 裁定集量測（verification-only）

- Tasks: T009
- Outcome: 判斷在裁定集與三篇樣本上的一致與不一致，逐次列出
- Prerequisites: Unit 4；`[user]` 核可
- Verification: 跑 2 次，讀數寫進 `evaluation.md`；樣本內的量測（`research.md` R6）
- Review: `evaluation.md`
- Merge or split: 決定要不要接線，排在接線之前、自成一個
- Unchecked assumptions: none

### Unit 6: 選材純函數

- Tasks: T010、T011
- Outcome: 排除離題、從切題的補滿、觸發篇數不變
- Prerequisites: 無
- Verification: `tests/unit/test_digest_relevance_select.py`；拿掉排除或拿掉補滿各要紅
- Review: `src/topic_scoring.py`、`tests/unit/test_digest_relevance_select.py`
- Merge or split: 純函數自成一個結果，接線（Unit 7）用它
- Unchecked assumptions: none

### Unit 7: 接線、設定與預算紀錄

- Tasks: T012、T013、T014
- Outcome: 週報照設定判斷、排除、印 log、失敗退回；呼叫上限寫進 `docs/external-services.md`
- Prerequisites: Unit 3、Unit 5、Unit 6
- Verification: `tests/unit/test_digest_relevance_weekly.py`；每條失敗路徑一個「失敗時照常通過」的突變要紅
- Review: `scripts/traffic_weekly_analysis.py`、`.github/workflows/weekly-traffic.yml`、`.github/workflows/weekly-dry-run.yml`、`src/pipeline_config.py`、`config/pipeline_config.example.yml`、`docs/external-services.md`、`tests/unit/test_digest_relevance_weekly.py`
- Merge or split: 接線、設定與預算是同一個上線前提
- Unchecked assumptions: none

### Unit 8: 量測腳本的重播模式

- Tasks: T015
- Outcome: 7 週的池跑新選材，對基準算離題數與誤殺
- Prerequisites: Unit 1、Unit 2、Unit 7
- Verification: `tests/unit/test_measure_digest_relevance.py` 的重播案例；拿掉只依標題分列要紅
- Review: `scripts/measure_digest_relevance.py`、`tests/unit/test_measure_digest_relevance.py`
- Merge or split: 是程式，要審；跑它的量測是 Unit 9
- Unchecked assumptions: none

### Unit 9: 重播量測（verification-only）

- Tasks: T016、T017
- Outcome: 7 週新選材的離題數與誤殺，每週 2 次，複核過
- Prerequisites: Unit 8；`[user]` 核可
- Verification: 讀數寫進 `evaluation.md`
- Review: `evaluation.md`
- Merge or split: 決定上不上線，自成一個
- Unchecked assumptions: none

### Unit 10: 上線

- Tasks: T018
- Outcome: 正式設定打開、讀回比對、GNS-007 移出、讀回那一列開好
- Prerequisites: Unit 16、Unit 17 過；`[user]` 核可
- Verification: `gh variable get` 讀回比對；`backlog.py check`
- Review: `config/pipeline_config.example.yml`、`specs/BACKLOG.md`、交通驗收的變動檔
- Merge or split: 改設定與它的紀錄在同一個時刻
- Unchecked assumptions: none

### Unit 11: GNS-009 的處置（verification-only）

- Tasks: T019
- Outcome: 處置與依據寫好，那一列改好（已完成）
- Prerequisites: 無
- Verification: `research.md` R7、`specs/BACKLOG.md` 的 `GNS-009`
- Review: 同上
- Merge or split: 規劃階段的紀錄，跟其他 unit 無關
- Unchecked assumptions: none

### Unit 12: spec-wide review（verification-only）

- Tasks: T020
- Outcome: 每條 FR／SC 有咬得到的測試或量測，GAP 有處置
- Prerequisites: Unit 1～Unit 10、Unit 14～Unit 17
- Verification: `speckit-implement` step 9a 的矩陣
- Review: 片 4 PR 的 `## 審核`
- Merge or split: 整個 spec 一次
- Unchecked assumptions: none

### Unit 13: 讀回（verification-only）

- Tasks: T021
- Outcome: 上線後連兩次正式週報的讀回
- Prerequisites: Unit 10 上線
- Verification: 讀那兩次 run 的 log 與報告
- Review: `evaluation.md`、`specs/BACKLOG.md`
- Merge or split: 憲章要求讀回自成一片
- Unchecked assumptions: none

### Unit 14: 兩步判斷與接線

- Tasks: T022、T023、T024
- Outcome: 週報照判準分兩步判收或不收，失敗退回現行選材
- Prerequisites: Unit 6、Unit 7
- Verification: `tests/unit` 的判斷、選材、週報三個檔；判準少一個字、重送拿掉、有疑慮當收，各要紅
- Review: `src/analyzer.py`、`src/topic_scoring.py`、`scripts/traffic_weekly_analysis.py`、`contracts/relevance-judge.md`、兩個 workflow
- Merge or split: 判斷與接線共用同一份回應契約，一起審
- Unchecked assumptions: 正式 UA 抓得到內文的比例沒有量過；`gemini-helium` 的輸出長度沒有量過（T027 量）

### Unit 15: 基準的收錄價值欄與量測腳本

- Tasks: T025
- Outcome: 離題與收錄價值分兩欄，重播走新的判斷
- Prerequisites: Unit 14
- Verification: `tests/unit/test_measure_digest_relevance.py`；當時選進的離題是 4、2、5、7、4、6、6
- Review: `baseline-revisions.jsonl`（或新的檔）、`scripts/measure_digest_relevance.py` 與它的測試
- Merge or split: 資料與讀它的程式要同時改
- Unchecked assumptions: none

### Unit 16: 樣本與重播量測（verification-only）

- Tasks: T027、T028、T026
- Outcome: SC-004、SC-002 的讀數，實際用量寫進預算紀錄
- Prerequisites: Unit 14、Unit 15；`[user]` 核可
- Verification: 讀數寫進 `evaluation.md`
- Review: `evaluation.md`、`docs/external-services.md`
- Merge or split: 決定上不上線，自成一個
- Unchecked assumptions: none

### Unit 17: 收錄價值的盲測（verification-only）

- Tasks: T029
- Outcome: SC-003 過或沒過
- Prerequisites: Unit 14、Unit 16 的 T027；2027-01-04 的交通週報跑完；`[user]` 核可
- Verification: 讀數寫進 `evaluation.md`
- Review: `evaluation.md`
- Merge or split: 要維護者逐篇判，跟 Unit 16 的時點不同
- Unchecked assumptions: none

## Implementation Strategy

1. 開 draft PR（片 0＋片 1），合進 `origin/main`。
2. 片 1（US1 基準）與片 2（判斷與選材）並行；片 2 的 T009 量過才接線。
3. 兩片都完成後做片 3：重播量測。Gate 沒過，回 plan 定了單一判準（2026-12-31）。
4. 片 4：先寫兩步判斷與接線，再跑樣本、重播與盲測，都過才上線。
5. 上線後兩週讀回。
