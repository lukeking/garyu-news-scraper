# Quickstart: 事故現場的證據（spec 021）

本機用 `.venv/bin/python`。呼叫 Gemini 的步驟會計費、跟正式週報共用同一個月預算（NT$300），每批開跑前先列範圍與費用估計，核可才跑（已定 2026-11-19）。

## 片 1：A 軸（SC-001）

018 的六組輸入：09-28「機車事故 · UDN」4 篇。新聞內文在本機 `research/2026-11-08-intersection-data-probe/data/`，紀錄文字在 repo（片 1 收進來）。

```bash
.venv/bin/python scripts/probe_a_axis.py --expect-model gemini-4-neon --group real \
    --bodies <內文.json> --prefix <真實警方紀錄.json> --out <scratch>/sc001 -- --week 2026-09-28 --topic "機車事故 · UDN" --out <scratch>/sc001/replay
```

六組（只有內文、拿掉工程欄位、無關紀錄、真實、反事實、正向案例）各跑 2 次。先看第一行「模型：…」是不是預期的模型。

費用：neon 三軸每份平均 US$0.175，用滿輸出上限約 US$0.98（`experiments/model-quality-carbon-vs-neon/`）。一輪 12 次，一般約 US$2.1，最壞約 US$11.8。
指令每改一版就再跑一輪；R1 是一次改一處，預計 2～4 輪。

指令有改時，範圍外的退步檢查（SC-001 的 Gate）：用最後一版把 018 SC-007 的 7 份各重生成 2 次，探針不帶 `--bodies`、`--prefix`（輸入是存下來的標題＋摘要），
`--` 之後照 018 `evaluation.md`「GNS-011 三軸報告的杜撰比率」節的表帶 `--week`、`--topic`。14 次，一般約 US$2.5，最壞約 US$13.7；只跑最後一版，不是每版都跑。

## 片 2：定位（SC-002）

```bash
.venv/bin/python scripts/measure_accident_site.py --reference specs/021-accident-site-evidence/reference-locations.json \
    --cache <gitignored 快取目錄> --out <scratch>/sc002
```

不呼叫 Gemini。抓原文每篇間隔 1 秒；21 篇約半分鐘，重跑讀快取。看最後一行的摘要與 `summary.reference`（定錯要是 0）。

## 片 3：比對（SC-003）

先下載三份警政署資料到快取目錄（data.gov.tw 12818、13139、177136 的資料集頁取下載網址），再：

```bash
.venv/bin/python scripts/measure_accident_site.py --reference specs/021-accident-site-evidence/reference-locations.json \
    --police a1_realtime=<A1 CSV> --police a2_monthly=<A2 目錄> --police yearly=<114 年 ZIP> \
    --cache <gitignored 快取目錄> --out <scratch>/sc003
```

不呼叫 Gemini。判成對上的每一件，逐欄對原始資料核一次（Gate：0 件接錯）。

## 片 4：欄位語意（SC-004）

片 3 對上的事故，用 `contracts/police-record-block.md` 的區塊當 `--prefix`，用探針重生成（不帶 `--bodies`：輸入維持標題＋摘要，FR-007），每份 2 次。費用＝對上的報告份數 × 2 × US$0.175（一般）。

## 讀回（SC-005）

片 1 merge 之後，第一份有事故熱點的交通週報。先確認那一次週報存在，再讀：

```bash
gh run list --workflow weekly-traffic.yml --limit 3
gh run view <run id> --log > <scratch>/weekly.log
```

在 log 找三軸那條路徑「模型尾段=」那一行；報告全文用公開的 Worker API 或資料庫讀，逐句核對 A 軸的放大機制有沒有來源沒寫的工程條件。
