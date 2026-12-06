# Contract: `scripts/measure_accident_site.py`（片 2、片 3）

讀存下來的三軸報告（Supabase 只讀，同重播腳本），抓原文、定位，有給警政署資料時再比對；結果寫成量測紀錄。不寫資料庫、不呼叫 Gemini。

## 用法

```text
python scripts/measure_accident_site.py --reports <週次:主題>[,…] | --reference <reference-locations.json> \
    [--police <資料集>=<檔或目錄> …] --cache <快取目錄> --out <目錄>
```

- `--reports`：要量的報告（週次與 `topic_label` 全名）；只處理三軸（`template` 是 `hot`）的報告，彙整略過並印一行。報告裡的每一篇都定位，不判一篇是不是事故（已定 2026-12-05）。
- `--reference`：SC-002 的人工判讀（`reference-locations.json`，每篇一筆：`report_id`（UUID 字串）、`article_id`（報告裡的 `[i]`）、`link`、`level`、`roads`、`event`）。
  給了就只量它列出的篇，逐篇跟它比，多寫一份對照表；篇用 `report_id`＋`article_id` 對，不只用 `article_id`；同一個 `event` 的篇算同一件事故（已定 2026-12-05）。
  依據的原句不在這份檔裡，留在本機 `research/2026-11-08-news-body-enrichment/data/reference-quotes.json`（gitignored，T017）。
- `--police`：`a1_realtime=`、`a2_monthly=`、`yearly=` 各給一個 CSV、ZIP 或目錄；沒給就只定位。
- `--cache`：原文 HTML 與下載檔的快取目錄，要在 gitignored 的路徑底下，不是就拒跑。原文 HTML 的鍵是資料庫存的 `link` 原字串（GN 解碼之前）的 SHA-256 十六進位：
  `<快取目錄>/html/<sha256>.html`；命中就不做 GN 解碼、不抓網頁（已定 2026-12-05：SC-002 先把 11-08 存下的頁面照這個鍵放進來再量，見 research R4）。
- `--out`：輸出目錄，要在 gitignored 的路徑底下，不是就拒跑：輸出的 JSON 與 `.md` 帶新聞原句。跟 `--cache` 一樣在讀 `.env` 與資料庫之前檢查，stderr 印一行寫明是 `--out`、為什麼拒跑（已定 2026-12-05）。

## 輸出

`<目錄>/measure-<時間>.json` 與同名 `.md`：

```json
{"run": {"started_at": "...", "reports": ["..."], "police": {"a1_realtime": {"period": "...", "rows": 0, "events": 0}}},
 "accidents": [{"…事故，data-model.md": "…", "matches": [{"…比對結果": "…"}]}],
 "summary": {"located": {"intersection": 0, "segment": 0, "none": 0},
             "match": {"a1_realtime": {"matched": 0, "mismatched": 0, "mismatched_differs": 0, "mismatched_unknown_only": 0, "multiple": 0, "no_record": 0}}}}
```

`mismatched_differs`、`mismatched_unknown_only` 是 `mismatched` 拆成的「有欄位不符」「只有欄位未知」兩個數（data-model.md「比對結果」）。

給了 `--reference` 時另加 `"reference": [{"report_id", "article_id", "event", "expected", "got", "agree"}]` 與 `summary.reference`（一致、定錯、漏定的篇數）。
`agree`：層級相同，而且兩邊都定位不到、或正規化之後的 `roads` 集合相同（不看順序）。漏定＝參考集有地點、系統定位不到；
定錯＝系統給出路口或路段、卻跟參考集不一致（層級或路名不同）；其餘是一致（已定 2026-12-05）。

## 印出的行（stdout，測試鎖住）

每一條放棄的路徑一行，帶原因（FR-006、FR-012）：

```text
定位：<報告 id> [<i>] 退回標題＋摘要：<原因>
定位：<報告 id> [<i>] 定位不到：<原因>
警方資料：<資料集> 不讀：缺欄位 <欄名>
警方資料：<資料集> <期別>，<列數> 列併成 <件數> 件
警方資料：<資料集> 略過 <N> 列頁尾
警方資料：<資料集> 略過說明檔 <檔名>
警方資料：<資料集> <M> 件併件時死傷或肇因不一致，取第一列
比對：<報告 id> [<i…>] 路段不比對：<路名>
比對：<報告 id> [<i…>] <資料集> <狀態>：<逐項結果>
```

退回那一行的原因是地點的 `fallback_reason`（抓原文失敗的原因），定位不到那一行的原因是 `reason`（定位不到的原因）；退回之後還是定位不到時兩行都印（data-model.md「地點」，已定 2026-12-05）。

最後一行固定是摘要：

```text
量測完成：事故 <N> 件、<M> 篇；路口 <a>、路段 <b>、定位不到 <c>；對上 <d>、對不上 <e>（有欄位不符 <e1>、只有欄位未知 <e2>）、找到多件 <f>、尚無紀錄 <g>
```

- `<M>` 是量了幾篇；路口、路段、定位不到數的也是篇。`<N>` 是參考集裡相異 `event` 的個數，只在給了 `--reference` 時有；`--reports` 時不判事故，開頭寫
  `量測完成：<M> 篇（不判事故）`（不判事故已定 2026-12-05；這一行的寫法已定 2026-12-06）。
- 第二個分號之前是定位那一半（片 2，T020 鎖）；從「對上」起是比對那一半（片 3，T028 鎖）。
- 比對那一半是三份資料加總的件次：一件事故對一份資料算一次；分資料集的數在 JSON 的 `summary.match`（已定 2026-12-06）。
- 「比對」那一行的 `<狀態>` 寫英文代碼（`matched`、`mismatched`、`multiple`、`no_record`），`[<i…>]` 寫成 `[2,3]`；`multiple` 後面接「；候選 N 件」，
  `no_record` 寫「事故日期 X 晚於資料最新的 Y」（已定 2026-12-06）。縮小之後那 1 件是併件不一致而記 `multiple` 時，接「；候選 1 件，併件不一致」（提案，2026-12-06）。
- 一份資料的行照這個順序：「<列數> 列併成 <件數> 件」、每個略過的說明檔（ZIP 裡的寫成 `<zip 檔名>/<說明檔名>`）、略過頁尾、併件不一致、這份資料的各條「比對」行；
  「路段不比對」每件事故印一次，印在讀任何一份資料之前（已定 2026-12-06）。略過的說明檔、頁尾與不一致的件數只印出，不進 `run.police`。
- 日期未知時，比對行的日期寫 `date=unknown（<原因>）`；早於資料最早的發生日期時寫「事故日期 X 早於資料最早的 Y」。略過頁尾、略過說明檔、併件不一致那三行，數是 0 或沒有時不印；
  路段不比對那一行每件事故印一次（已定 2026-12-06）。
