# Contract: `scripts/probe_a_axis.py`（片 1、片 4）

走真的 `scripts/replay_report_review.py` 的 `main(--regenerate)`，只換兩個邊界：讀進來的文章（`fetch_articles`）與送出的指令（只在消融時換：`HOT_TOPIC_PROMPT_TEMPLATE`；
`drop-skepticism` 換的是 system prompt `HOT_TOPIC_SYSTEM_PROMPT`，research R1 第 4 處）。
會呼叫 Gemini、照正式環境的 key 計費。

## 用法

```text
python scripts/probe_a_axis.py --expect-model <模型> --group <組名> [--bodies <內文.json>] \
    [--prefix <紀錄.json>] [--ablation none|drop-skepticism] --out <目錄> -- <重播參數…>
```

- `--expect-model`：三軸那條路徑該用的模型（例 `gemini-4-neon`）。跟 `_model_from_env("GEMINI_MODEL_HOT_TOPIC")` 解出來的不同就拒跑，印一行原因。
- `--bodies`（選填）：`{link: 內文}`。給了就把 summary 換成內文；報告裡任一篇沒有內文就拒跑（不拿殘缺的輸入重生成），印出缺的連結。內文會照現行 analyzer 的長度截斷（同 018 的六組）。
  沒給就用存下來的標題＋摘要，跟正式週報的輸入相同（FR-007）：片 4 的 SC-004、SC-001 範圍外那 7 份照這樣跑；片 1 的六組照 018 帶內文。
- `--prefix`：`{link: 接在內文前的紀錄文字}`，只接在列出的那幾篇；沒給 `--bodies` 時接在摘要前。紀錄文字收在 repo（警方紀錄是公開資料，反事實與正向案例是自己寫的）；新聞內文留在本機。
- `--ablation`：每段要刪的字串斷言剛好出現 1 次；送出的指令（含 system prompt）斷言不含它。
- `--` 之後原樣交給重播的 `main()`，帶 `--week`、`--topic`；`--regenerate` 與 `--out`（`<目錄>/<組名>-run<N>`）由探針自己加，不在 `--` 之後帶，帶了也以探針的為準。
  `--topic` 是彙整（重播的 `template_of()` 不是三軸）就拒跑：A 軸只在三軸報告裡，彙整走的是另一個模型變數。

載入順序照真入口：先載 `.env`、設好 `sys.path`，再 import `src.analyzer`（它在 import 時讀模型變數）。

## 輸出

`<目錄>/<組名>-run<N>/` 底下（N 從 1 起，取還沒有的那一個，不覆寫前一次）：

- 重播自己的 `.json`、`.md`（`regenerated.model` 是實際呼叫的模型，片 1 修的那一處）。
- `prompt.txt`：實際送出的 system prompt 與指令全文。
- `calls.json`：每次 `_call_gemini` 的 `model`、`max_output_tokens`、`timeout`、耗時。

## 印出的行（stdout，測試鎖住）

```text
模型：<實際呼叫的模型>（三軸那條路徑；預期 <--expect-model>）
內文替換：<N> 篇的 summary 換成內文（<最短>–<最長> 字），其中 <M> 篇前面接了紀錄
內文替換：沒有（用存下來的摘要），其中 <M> 篇前面接了紀錄
消融 <名稱>：刪 <K> 段，指令範本 <原長> → <新長> 字
```

「內文替換」兩種寫法擇一：給了 `--bodies` 印第一種，沒給印第二種。

拒跑時印一行原因、exit 2，不呼叫 Gemini：主題不是三軸、模型不符、給了 `--bodies` 而內文缺篇、消融字串不是剛好 1 次、送出的指令仍含要刪的字串。
