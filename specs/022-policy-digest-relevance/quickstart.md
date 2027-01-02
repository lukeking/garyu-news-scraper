# Quickstart: 政策彙整的選材判實質（GNS-007）

## 單元測試（片 2）

```bash
.venv/bin/python -m pytest tests/unit/test_digest_relevance_select.py tests/unit/test_digest_inclusion_judge.py -q
.venv/bin/python -m pytest tests/unit -q   # 全套，CI 的 unit 跑的是這個（註解閘除外）
```

不呼叫生成式 AI：判斷呼叫用假的回應替換，選材、log 行、退回都跑真的函數。

## 重建一週的池（片 1，唯讀）

```bash
.venv/bin/python scripts/replay_digest_pool.py <RUN_ID> --category 道安政策
```

先對它印的池組成跟那一次 log 的「池組成」行（FR-001）。要 `gh`，讀本機 `.env` 的資料庫設定，不寫入。

## 量測（片 3、片 4，會呼叫生成式 AI）

開跑前先列範圍與估計（research R4），核可才跑；每一項至少 2 次（FR-012）。指令與參數在 `scripts/measure_digest_relevance.py --help`，讀數寫進 `evaluation.md`。

片 4 的三種模式：`samples`（SC-004 的三篇樣本）、`replay`（7 週重播，SC-002）、`pool <檔>`（一份池，SC-003 的盲測）。池的檔用下面這一條產生：

```bash
.venv/bin/python scripts/replay_digest_pool.py <RUN_ID> --list --week <週一 YYYY-MM-DD> > <檔>
```

### 盲測的抽法（SC-003，T029）

2027-01-02 寫死，那時 2027-01-04 的池還不存在。細節是提案，請維護者核可費用時一起確認；要改就在開跑之前改，並寫明改了什麼。

- 母體：那一週有效池裡的文章（判斷真的會判的那些），扣掉基準、收錄價值的判定與 2026-12-28 那一週的池裡有的：第四版的判準是看過它們才寫的。抓不到內文的不排除，題目照實寫「內文抓不到」，附網頁簡介或資料庫的摘要。
- 抽法：母體的連結由小到大排，`random.Random(1091042175).sample(連結, 12)`，不放回；種子由程式產生。題號照抽出來的順序，不依判定分組。
- 母體不到 12 篇，或那一週沒有觸發政策彙整，就停下來問，不自己改篇數或門檻。

```bash
RUN=<2027-01-04 交通週報的 run ID>; WEEK=2027-01-04
OUT=~/.agents/evidence/garyu-news-scraper/022-blind-20270104
OLD=~/.agents/evidence/garyu-news-scraper/022-two-role-20261228/pool.jsonl
SPEC=specs/022-policy-digest-relevance
mkdir -p "$OUT" &&
.venv/bin/python scripts/replay_digest_pool.py "$RUN" --list --week "$WEEK" > "$OUT/pool.jsonl" &&
.venv/bin/python - "$OUT/pool.jsonl" "$OLD" "$SPEC/baseline.jsonl" "$SPEC/inclusion-rulings.jsonl" > "$OUT/sample.jsonl" <<'PY'
import json, random, sys
sys.path[:0] = [".", "scripts"]
from measure_digest_relevance import digest_config
from src.topic_scoring import digest_effective_pool
rows = lambda path: [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
pool, seen = rows(sys.argv[1]), {r["link"] for path in sys.argv[2:] for r in rows(path)}
effective = digest_effective_pool(pool, digest_config())
frame = {r["link"]: r for r in effective if r["link"] not in seen}
print(f"池 {len(pool)} 篇、有效池 {len(effective)} 篇、看過的 {len(effective) - len(frame)} 篇、母體 {len(frame)} 篇", file=sys.stderr)
for n, link in enumerate(random.Random(1091042175).sample(sorted(frame), 12), 1):
    print(json.dumps({"no": n, "title": frame[link]["title"], "link": link}, ensure_ascii=False))
PY
wc -l "$OUT/sample.jsonl"
```

順序：

1. 抽 12 篇，寫內文重點，逐篇跟原文對一次（數字、具體做法、質疑的意見都要列）。
2. 費用核可之後跑 `scripts/measure_digest_relevance.py pool "$OUT/pool.jsonl"` 兩次，各導進一個檔。維護者回完 12 篇之前，只看模型行、「判斷有執行」那一行與篇數，不看逐篇的判定。印「判斷沒有執行」的那一次不算，重跑；超過核可的呼叫數就停下來問。
3. 維護者逐篇回收或不收，原話存進 `$OUT`。
4. 每一次各算錯幾篇：模型的「有疑慮」當不收，收錯與漏收都算。兩次都最多 2 篇才過。
5. 算完才標出 12 篇裡哪幾篇是民意代表質詢、記者會或選舉新聞，跟結果一起寫進 `evaluation.md`「SC-003」。

## 不發布的跑法

`weekly-dry-run.yml` 的 `dry-full` 會呼叫判斷，算進它印的生成式 AI 呼叫次數；`dry-input` 在生成式 AI 之前停（`docs/dry-run.md`）。
