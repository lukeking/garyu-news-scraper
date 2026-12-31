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

## 不發布的跑法

`weekly-dry-run.yml` 的 `dry-full` 會呼叫判斷，算進它印的生成式 AI 呼叫次數；`dry-input` 在生成式 AI 之前停（`docs/dry-run.md`）。
