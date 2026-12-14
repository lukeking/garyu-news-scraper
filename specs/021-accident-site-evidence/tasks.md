# Tasks: 事故現場的證據——A 軸先修穩，再從內文定位、接警政署逐案紀錄

**Input**: `specs/021-accident-site-evidence/` 的 spec.md、plan.md、research.md、data-model.md、contracts/、quickstart.md
**Tests**: 要寫。這個 repo 走 delegated-TDD（`CLAUDE.local.md`「Delegated-TDD 閘門接線」），實作 task 先寫會紅的測試。

## Format: `[ID] [P?] [Story] [Req] Description`

- **[P]**：可平行（不同檔、不依賴還沒做完的 task）
- **[Story]**：US1～US3（spec.md）
- **[Req]**：spec.md 的 FR／SC 編號
- 標記三態：`[ ]` → `[-]` 實作完、等審 → `[X]` 審過且 main 驗過；驗證型 task 由 main 驗完直接 `[X]`

> Markers: [ ] not started · [-] implemented, awaiting review · [X] reviewed + verified (verification-only task: main-verified)

## 分片（憲章「Layered Acceptance」，plan.md「分片」）

| 片 | Phase | 驗收範圍 | 驗法 | 等實跑 | PR |
|---|---|---|---|---|---|
| 1 | 1、3 | 功能本身、輸出 | 指令文字對 FR-001～FR-003 審＋單元測試；探針重生成六組，指令有改時加 018 SC-007 的 7 份（SC-001），呼叫 Gemini | 否 | 片 1 的 PR；`tz1` 照 T015 移出或留著、開讀回列；`2zc` 留著（片 4 才移出） |
| 2 | 4 | 功能本身、輸出 | 單元測試；21 篇參考集對人工判讀（SC-002），不呼叫 Gemini | 否 | 片 2 的 PR；`2zc` 留著（片 4 才移出） |
| 3 | 5 | 功能本身、輸出 | 單元測試；量對中率（SC-003），不呼叫 Gemini | 否 | 片 3 的 PR；`2zc` 留著 |
| 4 | 6、7 | 功能本身、輸出 | 區塊文字對 FR-010、FR-011 審＋單元測試；重生成（SC-004），呼叫 Gemini | 否 | 片 4 的 PR；移出 `2zc`、開「接不接進正式週報」那一列 |
| 讀回 | 8 | 讀回 | 讀正式週報（SC-005） | 是 | 讀回的 PR |

呼叫 Gemini 的 task（T009、T011、T013、T014、T032）開跑前先列範圍與費用估計，核可才跑（已定 2026-11-19；quickstart.md 的費用）。

---

## Phase 1: Setup——假設查證（片 1）

**Purpose**: spec.md Assumptions 裡現在就查得到的三條 `Unchecked`，用 11-08 下載在本機的警政署原始檔查（`research/2026-11-08-intersection-data-probe/raw/`）。結果寫進 `evaluation.md`「假設查證」。

- [X] T001 [P] 查「即時 A1 只收死亡事故」：讀 data.gov.tw 12818 的資料集說明，數 `raw/a1-realtime/NPA_TMA1.csv` 併成件之後死亡人數 0 的件數；寫進 `specs/021-accident-site-evidence/evaluation.md`，不成立就同時改 spec.md 那一條的標記與 research.md R6 的查詢順序
- [X] T002 [P] 查「國道與快速道路的事故在這三份資料裡」：在 A1 2026、A2 一個月檔、114 年度三份裡，依道路類別數國道、快速道路的列數；寫進 `specs/021-accident-site-evidence/evaluation.md`，結果寫回 spec.md 那一條
- [X] T003 [P] 查「週一的週報跑的時候，上週的事故已經在即時 A1 裡」：比 `NPA_TMA1.csv` 裡最新的發生日期與資料集的修改日期（11-08 下載時是 2026-11-07），只用 11-08 的本機檔，不重新下載（警政署資料是新的外部服務，片 3 的 T023 在 `docs/external-services.md` 加了那一列才用，憲章原則 IV）；把這一個樣本的上架延遲寫進 `specs/021-accident-site-evidence/evaluation.md`，結果寫回 spec.md 那一條；第二個樣本由 T029 用片 3 下載的檔量

---

## Phase 2: Foundational

無。各片的前置寫在各自的 phase 裡；片 4 依賴片 1 與片 3（見 Dependencies）。

---

## Phase 3: User Story 1 - A 軸只跟著來源寫到的工程內容走 (Priority: P1) 🎯 MVP（片 1）

**Goal**: A 軸的放大機制只用來源寫到的工程條件；只寫到設施名稱不算工程資料；保護性條件與不利條件分得開。
**Independent Test**: 018 的六組輸入在正式週報當時的三軸模型上各重生成至少 2 次（SC-001）。

### 量測工具（FR-004）

- [X] T004 [US1] [FR-004] 先寫會紅的測試：重生成結果的 `model` 是那個模板那條路徑實際用的模型——三軸讀 `GEMINI_MODEL_HOT_TOPIC`、彙整讀 `GEMINI_MODEL_DIGEST`，沒設時退回共用的那個；在 `tests/unit/test_replay_report_review.py`
- [X] T005 [US1] [FR-004] 改 `scripts/replay_report_review.py` 的 `regenerate()`，`model` 記成那條路徑實際用的模型；同一個 commit 改 `specs/BACKLOG.md` `GNS-20261123-wjt` 完成標準裡「已知的坑」那一句（坑已修）
- [X] T006 [US1] [FR-004] 先寫會紅的測試：`scripts/probe_a_axis.py` 的拒跑條件與印出的行（`contracts/probe-a-axis-cli.md`）——模型不符、給了 `--bodies` 而內文缺篇、消融字串不是剛好 1 次、送出的指令仍含要刪的字串，都 exit 2 且沒有呼叫 Gemini；`--prefix` 只接在列出的那幾篇；沒給 `--bodies` 時摘要照存下來的、`--prefix` 接在摘要前、印「內文替換：沒有」那一行；在 `tests/unit/test_probe_a_axis.py`（`_call_gemini` 與資料庫讀取換成假的邊界）
- [X] T007 [US1] [FR-004] 從 `research/2026-11-08-intersection-data-probe/scripts/probe_prompt_ablation.py` 收成 `scripts/probe_a_axis.py`：照契約改參數、模型檢查改讀三軸那條路徑、包住 `_call_gemini` 記下每次的 `model`、寫 `prompt.txt` 與 `calls.json`，消融加 `drop-skepticism`（research R1 第 4 處）
- [X] T008 [US1] [SC-001] 六組接在 [1][2] 前的紀錄文字收進 `tests/fixtures/accident_site/a_axis_groups.json`（照 018 `evaluation.md`「GNS-20261108-5xf」節逐字；新聞原文內文不收，留在本機；
  正向案例改寫過的內文含新聞原文的句子，也只留本機，已定 2026-12-01）；寫一條測試讀它，斷言六組都在、接紀錄的五組紀錄非空（只有內文那組不接紀錄）

### 指令與量測（FR-001～FR-003、SC-001）

- [X] T009 [US1] [SC-001] 驗證型：現行指令在 neon 上的基準——六組各重生成 2 次（12 次），逐次記 [1][2] 與 [3][4] 的分類、放大機制原句、實際的模型，寫進 `specs/021-accident-site-evidence/evaluation.md`「SC-001 基準」
- [X] T010 [US1] [FR-001, FR-002] 依 T009：Gate 沒過時，在 `src/analyzer.py` 的 `HOT_TOPIC_PROMPT_TEMPLATE` A 軸段做 research R1 第 1、2 處，先在 `tests/unit/test_digest_prompt.py` 寫會紅的文字斷言（新句子在 A 軸段的判定順序裡、剛好一次）；Gate 已過時不改，在 `evaluation.md` 寫明理由
- [X] T011 [US1] [SC-001] 驗證型：T010 之後六組各重生成 2 次，同 T009 的格式寫進 `evaluation.md`「SC-001 第 1 版」；T010 沒改指令時略過並寫明
- [X] T012 [US1] [FR-003] 依 T011（或 T009）：「分得開」或「到得了」沒過時，在 `src/analyzer.py` A 軸段做 research R1 第 3 處，先在 `tests/unit/test_digest_prompt.py` 寫會紅的文字斷言；兩階都過時不改，在 `evaluation.md` 寫明理由
- [X] T013 [US1] [SC-001] 驗證型：T012 之後六組各重生成 2 次，寫進 `evaluation.md`「SC-001 第 2 版」；還分不穩時用 `--ablation drop-skepticism` 跑真實與反事實兩組各 2 次當診斷（research R1 第 4 處），另記一節
- [X] T014 [US1] [SC-001] 驗證型：T010 或 T012 改了指令時，用最後一版把 018 SC-007 的 7 份（018 `evaluation.md`「GNS-011 三軸報告的杜撰比率」節的取樣）各重生成 2 次（探針不帶 `--bodies`、`--prefix`），逐次記非事故寫成事故、`interweave_sum` 的命中與其餘四類；指令沒改時略過並寫明。
  再在 `specs/021-accident-site-evidence/evaluation.md` 寫 SC-001 的結論——爬到第幾階、逐次的表、門檻沒涵蓋的部分（[3][4] 的分類、`check_report()` 的命中、7 份的其餘四類）有沒有退步
- [X] T015 [US1] [SC-005] 片 1 的收尾紀錄：`tz1` 的完成標準成立（SC-001 爬到「分得開」與「到得了」，或 `evaluation.md` 寫了不改的理由）才 `backlog.py remove specs/BACKLOG.md GNS-20261108-tz1`；
  只過門檻時那一列留著，小節補上片 1 爬到哪裡、還差什麼，「換成 `gemini-4-carbon`」那段改成現況（三軸 2026-11-23 起是 `gemini-4-neon`）。`backlog.py add` 開 SC-005 的讀回列（`due:` 照 research R8：片 1 merge 之後的下一個週四）；
  PR 內文寫原則 I～III 的符合情形、這一片的驗收範圍、驗法、結果，`tz1` 移出或留著的理由，與 `2zc` 留到片 4 才移出

**Checkpoint**: 片 1 的 PR 可以轉 ready、merge；merge 就上線。

---

## Phase 4: User Story 2 - 事故的地點從內文定位到路口或路段 (Priority: P2)（片 2）

**Goal**: 存下來的三軸報告裡每件事故定位到路口、路段或定位不到，附原句與原因。
**Independent Test**: 21 篇參考集對人工判讀（SC-002）。

- [X] T016 [US2] [FR-005] 快取目錄 `.cache/accident_site/` 要在 gitignore 底下：`.gitignore` 既有的 `.cache` 已涵蓋，不另加行（`test_the_real_gitignore_check` 鎖住；Unit 5 審核 `f6ed5b0-9`）；`scripts/measure_accident_site.py` 的 `--cache` 不在 gitignored 路徑底下就拒跑（T020 的測試鎖住）
- [X] T017 [US2] [SC-002] 把 `research/2026-11-08-news-body-enrichment/README.md`「量測一」的人工判讀轉成 `specs/021-accident-site-evidence/reference-locations.json`
  （報告 id（UUID 字串，取自 `data/replay/*.json` 的 `report_id`）、`[i]`、連結（同一份的 `sources[i-1].link`）、層級、路名、`event`（人工判讀，同一件事故同一個鍵）；21 篇），
  逐篇對 research 的原始資料核一次。期望的層級取 README 的「內文」欄（寫「同」的取「標題＋摘要」欄）；README 的六層（路口、地標、路段、行政區、縣市、無）怎麼對到三層，
  寫進 `evaluation.md`「SC-002」（例：09-21 [1] 的地標算路段）。依據的原句逐篇從 `data/bodies.json` 挑，存本機 `research/2026-11-08-news-body-enrichment/data/reference-quotes.json`
  （gitignored；新聞原文的句子不進 repo，同 T008）。挑原句、判 `event` 是判斷，不是轉錄，自成要審的 Unit 5a，排在 T018～T021 之前；審過之後定位的 executor 只讀它、不改它（已定 2026-12-05）
- [X] T018 [P] [US2] [FR-005] 先寫會紅的測試：`locate()` 用字面值的句子——「A 與 B 路口」「A、B 路口」「A/B 交岔路口」「A 和 B 口」判路口，`roads` 照字面（「八德、復興路口」是 `['八德','復興路']`，不展開共用的字尾，已定 2026-12-05）；一條路名加門牌、里程或「路段」判路段；台／臺、段的中文數字正規化；一篇寫兩件分不開時 `multiple_events`；沒有地點時 `no_location_in_text`；在 `tests/unit/test_accident_site.py`
- [X] T019 [US2] [FR-005] 在 `src/accident_site.py` 實作 `locate()`（data-model.md「地點」）
- [X] T020 [US2] [FR-006, FR-007, FR-013] 先寫會紅的測試：`scripts/measure_accident_site.py` 的抓原文與退回——資料庫只有標題時照樣抓原文、抓得到就從內文定位；GN 解碼失敗、HTTP 失敗、例外各印出 `contracts/measure-cli.md` 那一行並退回標題＋摘要；
  資料庫只有標題、原文也抓不到時印定位不到、原因 `title_only`；快取照契約的鍵命中就不解碼、不重抓；`--reference` 只量列出的篇、用報告 id＋`[i]` 對（兩份報告的同一個 `[i]` 不混），對照表（一致、定錯、漏定；`agree` 照 `contracts/measure-cli.md`：路名比集合、不看順序，層級對、路名錯算定錯）；
  `--reports` 逐篇定位、不判事故；最後一行摘要的定位那一半（比對那一半由 T028 鎖）。[FR-013] 照 `tests/unit/test_replay_report_review.py:195-199` 的寫法：整次執行沒有寫入、讀的表只有 `hot_topic_reports` 與 `articles`、沒有呼叫 Gemini。
  [FR-007] 靜態測試：正式管線的模組（`weekly-traffic.yml` 跑的 `main.py`、`scripts/traffic_weekly_analysis.py`，與 `src/` 的分析與儲存模組 `src/analyzer.py`、`src/storage.py`、`src/pipeline/`）都不 import `accident_site`。
  在 `tests/unit/test_measure_accident_site.py`（`requests` 與資料庫讀取換成假的邊界）
- [X] T021 [US2] [FR-005, FR-006] 實作 `scripts/measure_accident_site.py` 的定位部分（`--reports`、`--reference`、`--cache`、`--out`），抓原文沿用 `src/gn_resolver.py` 的解碼與 `_HEADERS`、每篇間隔 1 秒（research R4）
- [X] T022 [US2] [SC-002] 驗證型：先把 `research/2026-11-08-news-body-enrichment/raw/html/` 的 21 篇（`<週>_<i>_.html`，照 `data/replay/*.json` 的 `sources` 順序對到 `link`）照 `contracts/measure-cli.md` 的快取鍵放進快取，
  再跑參考集，把逐篇的一致、定錯、漏定與原因寫進 `specs/021-accident-site-evidence/evaluation.md`「SC-002」，寫明爬到第幾階；另用空的快取目錄重抓一次，重抓失敗的篇與原因另列一段，不算進 Gate 與階梯（已定 2026-12-05）。
  原因是 `no_location_in_text` 的漏定逐篇標「內文沒寫」或「寫了但規則不收」（依本機原句判，Unit 5 審核 finding `c88ee5a-4`，已定 2026-12-05）；
  快取命中的頁面沒有 header 編碼，漏定數若跟 11-08 `bodies.json` 的頁面檢查（一致 12、定錯 0、漏定 9）對不上，先查解碼

**Checkpoint**: 片 2 的 PR；`2zc` 那一列留著，PR 內文寫明為什麼（片 4 才移出）。

---

## Phase 5: User Story 3 - 對上警政署紀錄：併件與比對 (Priority: P3)（片 3）

**Goal**: 三份警政署資料併成件，定位到的事故逐件比對，量對中率。
**Independent Test**: 定位得到的事故逐件比對（SC-003）。

- [X] T023 [US3] [FR-008] 在 `docs/external-services.md` 加警政署開放資料一列（免費、不用 key、各資料集下載量、間隔）；查 `opdadm.moi.gov.tw` 的 `robots.txt`，結果寫在那一列
- [X] T024 [P] [US3] [FR-008, FR-012] 先寫會紅的測試：讀警政署 CSV、每個當事者一列用「發生日期＋發生時間＋發生地點」併成一件、缺要用的欄位時拒讀並說出缺哪一欄；fixture 是從公開資料取的幾列，放 `tests/fixtures/accident_site/police_*.csv`；在 `tests/unit/test_accident_site.py`
- [X] T025 [US3] [FR-008, FR-012] 在 `src/accident_site.py` 實作讀檔與併件（data-model.md「警方紀錄」）
- [X] T026 [P] [US3] [FR-009] 先寫會紅的測試：新聞事故的日期（發布時間加「今天」「昨（21）日」）、時段、車種、死傷的抽取；比對的四種結果——四項都相符且只有一件才對上、任一項未知不算相符、兩件以上是找到多件、日期晚於資料最新一期是尚無紀錄、對不上時 `checks` 寫出是哪一項；在 `tests/unit/test_accident_site.py`
- [X] T027 [US3] [FR-009] 在 `src/accident_site.py` 實作抽取與比對（research R6、data-model.md「比對結果」）
- [X] T028 [US3] [FR-008, FR-009, FR-012, FR-013] `scripts/measure_accident_site.py` 接上 `--police`，印 `contracts/measure-cli.md` 的「警方資料」「比對」各行與摘要（比對那一半，含對不上的兩個數）；測試加在 `tests/unit/test_measure_accident_site.py`，
  並照 T020 的 [FR-013] 那條：接上 `--police` 之後整次執行仍沒有寫入、讀的表只有 `hot_topic_reports` 與 `articles`、沒有呼叫 Gemini
- [X] T029 [US3] [SC-003] 驗證型：下載三份資料到快取，跑參考集裡定位得到的事故；判成對上的每一件逐欄對原始列核一次，並讀原文核對事故日期（已定 2026-12-06，data-model「比對結果」）；把分資料集的件數、對不上的欄位（分「有欄位不符」「只有欄位未知」兩個數）、找到多件與尚無紀錄寫進 `specs/021-accident-site-evidence/evaluation.md`「SC-003」；T003 的上架延遲用這次的檔再對一次

**Checkpoint**: 片 3 的 PR；`2zc` 那一列留著。

---

## Phase 6: User Story 3 - 紀錄區塊與欄位語意 (Priority: P3)（片 4）

**Goal**: 對上的事故，紀錄連同語意接進重生成的報告；報告不把預設值讀成故障、不把警方研判標成直接證據。
**Independent Test**: 對上的事故重生成（SC-004）。

- [X] T030 [P] [US3] [FR-010, FR-011] 先寫會紅的測試：`contracts/police-record-block.md` 的區塊用字面值鎖——同一件紀錄逐字相同、光線是「有照明未開啟或故障」才加註記、缺值寫「未載」、肇因那一行的標頭固定；在 `tests/unit/test_accident_site.py`
- [X] T031 [US3] [FR-010, FR-011] 在 `src/accident_site.py` 實作紀錄區塊；讀檔補讀「事故類型及型態」大類、子類兩欄（已定 2026-12-12，fixture 跟著補）
- [X] T032 [US3] [SC-004] 驗證型：T029 對上的事故，用 `scripts/probe_a_axis.py --prefix` 把區塊接在那幾篇前面重生成（不帶 `--bodies`：輸入維持標題＋摘要，FR-007），每份 2 次；逐句核對照明、肇因研判、出處，寫進 `specs/021-accident-site-evidence/evaluation.md`「SC-004」。T029 沒有任何一件對上時略過並寫明

---

## Phase 7: Polish & Cross-Cutting Concerns（片 4）

- [X] T033 片 4 的收尾紀錄（2026-12-12 main 驗完：移出 `2zc`、開 `GNS-20261212-32x`）：`backlog.py remove specs/BACKLOG.md GNS-20261108-2zc`；`backlog.py add` 開「警方紀錄接不接進正式週報」那一列（觸發：SC-003 的對中率；完成標準要先查 spec.md 的兩條 Actions 假設：抓得到原文的比例、抓得到 data.gov.tw）
- [X] T034 spec-wide review（`speckit-implement` step 9a）：讀回以外的 task 都完成之後跑一次，結果與每條 GAP 的去向寫進片 4 PR 的 `## 審核`

---

## Phase 8: Post-merge read-back（片 1 上線之後）

- [X] T035 [SC-005] 驗證型（2026-12-14 讀 12-14 的交通週報 run `49275324052`，斷言 0 處、模型行在，結果在 `evaluation.md`「SC-005 讀回」）：片 1 merge 之後第一份有事故熱點的交通週報（預期在 merge 之後的下一個週一；沒有事故熱點就順延到有的那一週，T015 開的讀回列跟著改日期）——先確認那一次週報存在，讀每份三軸報告的 A 軸分類與放大機制原句、log 裡三軸那條路徑「模型尾段=」那一行；寫進 `specs/021-accident-site-evidence/evaluation.md`「SC-005」，讀回的 PR 移出 T015 開的那一列

---

## Phase 9: Convergence

spec-wide review（`spec-reviewer`，受審 `4fa3050`，2026-12-12）找到、要補的兩個缺口（已定 2026-12-12）；其餘接受的在 `signoff.md`。
兩條改的是已經 merge 的片 3（`#259`）與片 2（`#257`），照憲章「Layered Acceptance」這是它們的修正片，有自己的 PR。

**驗收範圍**: 修正（片 2、片 3）｜**用什麼驗**: 單元測試｜**要等實跑嗎**: 不用｜**PR**: `021-convergence`（`#262`）

- [X] T036 [FR-008] 測試（2026-12-12 審過：tdd-reviewer 核准 `175d10a`，非阻擋的只差秒由 main 補在 `a7f3c40`）：讀警方檔時併件的鍵是日期、時間、地點三樣。同日同時、地點不同的兩列是兩件；同時同地、日期不同的兩列也是兩件。鍵拿掉日期或拿掉地點時要紅（2026-12-12 重現：兩種都是全套 2233 照過）
- [X] T037 [SC-002] 測試（2026-12-12 審過：tdd-reviewer 核准 `175d10a`，非阻擋的反方向層級由 main 補在 `a7f3c40`）：`agree()` 層級不同就不一致。參考集是定位不到、工具定成路口時是定錯（`wrong`），不是一致。拿掉層級那道條件時要紅（2026-12-12 重現：全套 2233 照過；現在的參考集 21 筆都有地點，正式量測走不到這條）

---

## Dependencies & Execution Order

### Phase Dependencies

- Phase 1（假設查證）：不依賴任何 task，跟 Phase 3 同在片 1。
- Phase 3（US1）：T004→T005、T006→T007 先做；T009 依賴 T007、T008；T010→T011→T012→T013→T014 依序；T015 在片 1 最後。
- Phase 4（US2）：不依賴 Phase 3 的程式，可以跟片 1 平行開發，但照已定的順序，片 1 先 merge。T017 審過才開 T018～T021（已定 2026-12-05）；T018→T019、T020→T021；T022 依賴 T017、T021。
- Phase 5（US3 比對）：依賴 Phase 4 的定位（T019、T021）。T024→T025、T026→T027；T028 依賴 T025、T027；T029 依賴 T028。
- Phase 6（US3 區塊）：依賴 Phase 3（A 軸已修，探針可用）與 T029（對上的事故）。
- Phase 7：T033 在片 4 最後；T034 在讀回以外都完成之後。
- Phase 8：等片 1 上線之後的正式週報，不擋其他片。
- Phase 9（Convergence）：T034 的 GAP；片 2、片 3 已 merge，修正片自己一個 PR，不擋片 4。

### User Story Dependencies

- US1：無。
- US2：無程式依賴；排在 US1 之後（已定 2026-11-09、2026-11-14）。
- US3：依賴 US2（地點）；它的片 4 依賴 US1（A 軸）。

### Parallel Opportunities

- T001、T002、T003 互相平行。
- T018 與 T020（不同的測試檔）平行；T024 與 T026 同一個測試檔，要排先後寫，但各自的實作 T025、T027 可以分開審。
- 片 2 的開發可以在片 1 等審核時進行。

---

## Review units

### Unit 1: 假設查證 (verification-only)

- Tasks: T001, T002, T003
- Outcome: 三條 `Unchecked` 假設各有結果寫在 `evaluation.md`，spec.md 的標記跟著改
- Prerequisites: 11-08 下載在本機的三份警政署原始檔；data.gov.tw 的資料集說明
- Verification: 計數的查詢與結果寫進紀錄；main 重跑一次查詢
- Review: `specs/021-accident-site-evidence/evaluation.md`、`spec.md` 的 Assumptions
- Merge or split: 只讀資料、只改紀錄，屬驗證型；跟 Unit 2 的量測工具沒有依賴
- Unchecked assumptions: 「即時 A1 只收死亡」→ T001；「國道與快速道路在資料裡」→ T002；「週報時上週的事故已在即時 A1」→ T003（T029 再對一次）。
  「Actions 抓得到原文的比例」「Actions 抓得到 data.gov.tw」：這個 spec 的定位與比對只在本機跑（FR-013），沒有 task 查得到；由 T033 開的那一列在決定接不接進正式週報時先查。
  「同一路口的歷史事故不在範圍」「號誌時制不在範圍」：是範圍的假設，程式查不了；有異議時改 spec，不開 task

### Unit 2: 量測工具記下實際的模型

- Tasks: T004, T005, T006, T007, T008
- Outcome: 重播與探針記下、檢查的是三軸那條路徑實際用的模型；探針照契約拒跑與輸出；六組的紀錄文字在 repo
- Prerequisites: `scripts/replay_report_review.py`（`#250` 之後的版本）；research 的探針
- Verification: `tests/unit/test_replay_report_review.py`、`tests/unit/test_probe_a_axis.py`、fixture 的測試；突變：模型比對改回共用設定、`--prefix` 接到每一篇、沒給 `--bodies` 時照樣拒跑，都要紅
- Review: `scripts/replay_report_review.py`、`scripts/probe_a_axis.py`、`tests/unit/test_replay_report_review.py`、`tests/unit/test_probe_a_axis.py`、`tests/fixtures/accident_site/a_axis_groups.json`、`contracts/probe-a-axis-cli.md`、`specs/BACKLOG.md`（`wjt` 那一句）
- Merge or split: 重播記錯模型與探針比錯模型是同一個量測工具的缺口，一起才讓 SC-001 的「實際的模型」成立；指令修改（Unit 3）是另一個結果
- Unchecked assumptions: none

### Unit 3: A 軸指令修正

- Tasks: T010, T012
- Outcome: A 軸段寫進 research R1 第 1～3 處（照 T009、T011 的結果決定做哪幾處），或寫明不改的理由
- Prerequisites: Unit 2；T009 的基準（決定改不改）
- Verification: `tests/unit/test_digest_prompt.py` 的文字斷言；行為由 Unit 4 的重生成驗（SC-001）
- Review: `src/analyzer.py`（`HOT_TOPIC_PROMPT_TEMPLATE` 的 A 軸段）、`tests/unit/test_digest_prompt.py`、`research.md` R1
- Merge or split: 兩處都改同一段指令、對著同一個 SC；跟量測（Unit 4）分開，因為量測只跑既有入口、只寫紀錄
- Unchecked assumptions: none

### Unit 4: SC-001 量測與片 1 收尾 (verification-only)

- Tasks: T009, T011, T013, T014, T015
- Outcome: SC-001 逐次的表與結論（指令有改時含 018 SC-007 的 7 份）；`tz1` 照完成標準移出或留著、讀回列開好
- Prerequisites: Unit 2（探針）；T011、T013 在 Unit 3 對應的修改之後；每批的費用核可
- Verification: 探針的輸出檔（`prompt.txt`、`calls.json`、重播的 `.json`）；main 對 `evaluation.md` 的表逐次對原始輸出
- Review: `specs/021-accident-site-evidence/evaluation.md`、`specs/BACKLOG.md`
- Merge or split: 只跑探針、只寫紀錄與 BACKLOG，屬驗證型
- Unchecked assumptions: none

### Unit 5a: 參考集

- Tasks: T017
- Outcome: 參考集的 JSON（21 篇）、本機的原句檔與六層對三層的對照
- Prerequisites: 本機 `research/2026-11-08-news-body-enrichment/`（README「量測一」、`data/replay/*.json`、`data/bodies.json`）
- Verification: reviewer 逐篇對 research 的重播輸出與內文核報告 id、連結、層級、路名、`event` 與原句
- Review: `specs/021-accident-site-evidence/reference-locations.json`、`evaluation.md`「SC-002」的六層對照、本機 `research/2026-11-08-news-body-enrichment/data/reference-quotes.json`
- Merge or split: 挑原句、判 `event` 是判斷，不是轉錄，自成一個要審的 unit，排在定位實作（Unit 5 的 T018～T021）之前；審過之後 Unit 5 的 executor 只讀它、不改它（已定 2026-12-05）
- Unchecked assumptions: none

### Unit 5: 定位

- Tasks: T016, T018, T019, T020, T021
- Outcome: `locate()` 與量測工具的定位部分照 data-model.md、`contracts/measure-cli.md`；每條放棄的路徑印原因
- Prerequisites: Unit 5a（審過的參考集，這個 unit 只讀、不改）；`src/gn_resolver.py`
- Verification: `tests/unit/test_accident_site.py`（定位）、`tests/unit/test_measure_accident_site.py`；突變：拿掉台／臺正規化、退回時不印原因、快取不在 gitignored 路徑仍照跑、加一筆資料庫寫入、`agree` 改成看路名順序或只比層級，都要紅
- Review: `src/accident_site.py`、`scripts/measure_accident_site.py`、兩支測試、`.gitignore`、`contracts/measure-cli.md`、`data-model.md`
- Merge or split: 定位的純函式與抓原文的 CLI 合起來才是「一份報告 → 每件事故的地點」；比對（Unit 7）是另一個結果；參考集是 Unit 5a
- Unchecked assumptions: none

### Unit 6: SC-002 量測 (verification-only)

- Tasks: T022
- Outcome: SC-002 逐篇的結果；重抓失敗的篇另列
- Prerequisites: Unit 5a、Unit 5；快取先放進 11-08 存下的頁面
- Verification: 量測工具的輸出；main 抽查定錯與漏定的每一篇
- Review: `evaluation.md`
- Merge or split: 只跑既有入口、只寫紀錄，屬驗證型；參考集（T017）是判斷，在 Unit 5a 審（已定 2026-12-05）
- Unchecked assumptions: none

### Unit 7: 警政署資料併件與比對

- Tasks: T023, T024, T025, T026, T027, T028
- Outcome: 三份資料併成件；新聞事故的抽取與四種比對結果；量測工具接上 `--police`；`docs/external-services.md` 那一列
- Prerequisites: Unit 5（地點）。`locate()` 的縣市與區現在會猜（「在社區中山路…」的區記成 `社區`、「新竹縣竹北市」的市記成 `竹北市`，違反 data-model「取不到就 null，不猜」）：
  比對要用縣市或區縮小候選時，先照 data-model 修成取不到就 null，附測試（Unit 5 審核 finding `c88ee5a-5`，移到這裡已定 2026-12-05）。
  比對用縣市或區縮小候選已定 2026-12-06（spec Clarifications「Session 2026-12-06」），所以這一條要做
- Verification: `tests/unit/test_accident_site.py`（併件、抽取、比對）、`tests/unit/test_measure_accident_site.py`；突變：未知當成相符、兩件以上仍判對上、缺欄位時照讀，都要紅
- Review: `src/accident_site.py`、`scripts/measure_accident_site.py`、兩支測試、`tests/fixtures/accident_site/police_*.csv`、`docs/external-services.md`、`data-model.md`
- Merge or split: 讀檔併件與比對合起來才是「一件事故 → 比對結果」；紀錄區塊（Unit 9）是另一個結果
- Unchecked assumptions: none

### Unit 8: SC-003 量測 (verification-only)

- Tasks: T029
- Outcome: 分資料集的對中率與逐件結果
- Prerequisites: Unit 7；三份資料下載到快取
- Verification: 判成對上的每一件逐欄對原始列，並讀原文核對事故日期；main 重核
- Review: `specs/021-accident-site-evidence/evaluation.md`
- Merge or split: 只跑既有入口、只寫紀錄
- Unchecked assumptions: none

### Unit 9: 紀錄區塊

- Tasks: T030, T031
- Outcome: 照 `contracts/police-record-block.md` 產生區塊
- Prerequisites: Unit 7（警方紀錄的形狀）
- Verification: `tests/unit/test_accident_site.py` 的字面值測試；突變：註記加到每個光線值、缺值不寫「未載」、讀檔漏讀事故類型，都要紅
- Review: `src/accident_site.py`、`tests/unit/test_accident_site.py`、`tests/fixtures/accident_site/`、`contracts/police-record-block.md`
- Merge or split: 一個產物；用它重生成（Unit 10）是量測
- Unchecked assumptions: none——契約原本沒寫的多欄接法、分隔符、缺值與事故類型已定 2026-12-12（spec Clarifications「Session 2026-12-12」）

### Unit 10: SC-004 量測與收尾 (verification-only)

- Tasks: T032, T033, T034
- Outcome: SC-004 的結果；`2zc` 移出、新列開好；spec-wide review 跑過、GAP 有去向
- Prerequisites: Unit 4、Unit 8、Unit 9；T032 的費用核可
- Verification: 重生成的輸出逐句核對；review 的結果寫在 PR
- Review: `specs/021-accident-site-evidence/evaluation.md`、`specs/BACKLOG.md`、片 4 PR 的 `## 審核`
- Merge or split: 量測與紀錄，屬驗證型；spec-wide review 不產生實作
- Unchecked assumptions: none

### Unit 11: SC-005 讀回 (verification-only)

- Tasks: T035
- Outcome: 片 1 上線後第一份有事故熱點的週報讀回
- Prerequisites: 片 1 merge；那一週的週報有事故熱點
- Verification: 那一次 run 的 log 與報告全文
- Review: `specs/021-accident-site-evidence/evaluation.md`、`specs/BACKLOG.md`
- Merge or split: 等正式週報，憲章要求自成一片
- Unchecked assumptions: none

### Unit 12: 片 2、片 3 的修正：併件鍵與一致的層級條件

- Tasks: T036、T037
- Outcome: 併件鍵的日期與地點、`agree()` 的層級條件各有一條改壞就會紅的測試
- Prerequisites: 片 2、片 3 已經 merge
- Verification: `python -m pytest tests/unit/test_accident_site.py tests/unit/test_measure_accident_site.py -q` 與全套摘要行；鍵拿掉日期、拿掉地點、拿掉層級條件各改壞一次要紅
- Review: `tests/unit/test_accident_site.py`、`tests/unit/test_measure_accident_site.py`、spec 的 FR-008、SC-002
- Merge or split: 兩條都只加測試、不改程式，一起送審
- Unchecked assumptions: none

要審的 unit（不算驗證型）：Unit 2、3、5a、5、7、9、12，共 7 個。

---

## Parallel Example: User Story 2

```text
T018 tests/unit/test_accident_site.py 的定位測試
T020 tests/unit/test_measure_accident_site.py 的抓原文與退回測試
```

---

## Implementation Strategy

1. 片 1（MVP）：Unit 1、2 → T009 基準（費用核可）→ Unit 3 依基準決定改不改 → Unit 4 量測 → PR、merge、上線。
2. 片 2：Unit 5a → Unit 5 → Unit 6；片 1 等審核時可以先做。
3. 片 3：Unit 7 → Unit 8。對中率出來之後，片 4 值不值得做看對上的件數（0 件時 T032 略過）。
4. 片 4：Unit 9 → Unit 10。
5. 讀回：片 1 上線之後的第一份有事故熱點的週報。
