# Contract: `scripts/measure_accident_site.py`（片 2、片 3）

讀存下來的三軸報告（Supabase 只讀，同重播腳本），抓原文、定位，有給警政署資料時再比對；結果寫成量測紀錄。不寫資料庫、不呼叫 Gemini。

## 用法

```text
python scripts/measure_accident_site.py --reports <週次:主題>[,…] | --reference <reference-locations.json> \
    [--police <資料集>=<檔或目錄> …] --cache <快取目錄> --out <目錄>
```

- `--reports`：要量的報告（週次與 `topic_label` 全名）；只處理三軸（`template` 是 `hot`）的報告，彙整略過並印一行。
- `--reference`：SC-002 的人工判讀。給了就把定位結果逐篇跟它比，多寫一份對照表。
- `--police`：`a1_realtime=`、`a2_monthly=`、`yearly=` 各給一個 CSV、ZIP 或目錄；沒給就只定位。
- `--cache`：原文 HTML 與下載檔的快取目錄，要在 gitignored 的路徑底下，不是就拒跑。

## 輸出

`<目錄>/measure-<時間>.json` 與同名 `.md`：

```json
{"run": {"started_at": "...", "reports": ["..."], "police": {"a1_realtime": {"period": "...", "rows": 0, "events": 0}}},
 "accidents": [{"…事故，data-model.md": "…", "matches": [{"…比對結果": "…"}]}],
 "summary": {"located": {"intersection": 0, "segment": 0, "none": 0},
             "match": {"a1_realtime": {"matched": 0, "mismatched": 0, "multiple": 0, "no_record": 0}}}}
```

給了 `--reference` 時另加 `"reference": [{"article_id", "expected", "got", "agree"}]` 與 `summary.reference`（一致、定錯、漏定的篇數）。

## 印出的行（stdout，測試鎖住）

每一條放棄的路徑一行，帶原因（FR-006、FR-012）：

```text
定位：<報告 id> [<i>] 退回標題＋摘要：<原因>
定位：<報告 id> [<i>] 定位不到：<原因>
警方資料：<資料集> 不讀：缺欄位 <欄名>
警方資料：<資料集> <期別>，<列數> 列併成 <件數> 件
比對：<報告 id> [<i…>] <資料集> <狀態>：<逐項結果>
```

最後一行固定是摘要：

```text
量測完成：事故 <N> 件；路口 <a>、路段 <b>、定位不到 <c>；對上 <d>、對不上 <e>、找到多件 <f>、尚無紀錄 <g>
```
