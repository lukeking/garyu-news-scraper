# Data Model: 事故現場的證據（spec 021）

都是量測工具在記憶體與輸出檔裡的形狀，不新增資料表（FR-013）。欄位名是輸出 JSON 的鍵。

## 事故（accident）

三軸報告裡的一件交通事故；可能對到好幾篇新聞（例 09-28 的 [1][2]）。

| 欄位 | 型別 | 說明 |
|---|---|---|
| `report_id` | str | `hot_topic_reports.id`（UUID 字串） |
| `article_ids` | list[int] | 報告裡的 `[i]`，1 起算；一篇要用報告 id＋`[i]` 才認得出來 |
| `event` | str \| null | 參考集的事件鍵（人工判讀，同一件事故同一個鍵）；`--reports` 時是 null |
| `links` | list[str] | 對應的文章連結 |
| `date` | str \| null | 事故日期 `YYYY-MM-DD`；推不出是 null |
| `time` | str \| null | `HH:MM`，或時段（「傍晚」「深夜」）；沒寫是 null |
| `vehicles` | list[str] | 新聞寫到的車種詞（原詞） |
| `deaths`、`injuries` | int \| null | 沒寫是 null |
| `location` | 地點 | 見下 |

規則：一篇寫到不只一件事故、分不開時，`location.level` 是 `none`，原因 `multiple_events`。

怎麼來（已定 2026-12-05）：`--reference` 時只取參考集列出的篇，同一個 `event` 的篇併成一件；`--reports` 時不判一篇是不是事故，每篇各一筆，`event` 是 null。

好幾篇的事故（已定 2026-12-06）：`location`、`date`、`time`、`vehicles`、`deaths`、`injuries` 都取 `[i]` 順序第一篇定位得到（`level` 不是 `none`）的那篇，不混篇；
都定位不到時取第一篇。`--reports` 每篇各一筆，比對也是每篇各一次。

## 地點（location）

| 欄位 | 型別 | 說明 |
|---|---|---|
| `level` | `intersection` \| `segment` \| `none` | 路口、路段、定位不到 |
| `city`、`district` | str \| null | 取不到就 null，不猜。已知限制：縣市後面接三個字加「區」的名詞不在排除清單上時，仍當成區（「工業區」「科學園區」）；只會讓比對漏接、不會接錯（提案，2026-12-06，Unit 7 審核 finding `aa3bd77-7`） |
| `roads` | list[str] | 路口兩條、路段一條，正規化後（臺→台的對照、段的數字一律阿拉伯）；照內文字面取，不展開共用的字尾、不補一路或二路（「八德、復興路口」是 `八德`、`復興路`，已定 2026-12-05） |
| `quote` | str \| null | 依據的原句 |
| `source` | `body` \| `title_summary` | 用的是內文，還是退回標題＋摘要 |
| `reason` | str \| null | 定位不到的原因：`title_only`（資料庫只有標題、原文也抓不到）、`no_location_in_text`（內文沒寫地點，或寫了但規則不收：路名不合形狀、左邊界不只一個；分不開的兩種由 T022 逐篇標，已定 2026-12-05，Unit 5 審核 finding `c88ee5a-4`）、`multiple_events`；定位到是 null（已定 2026-12-05） |
| `fallback_reason` | str \| null | 退回標題＋摘要時抓原文失敗的原因：`gn_decode_failed`、`http_<狀態碼>`、`fetch_error`、`empty_body`（頁面抓到了或快取命中，卻沒有 15 字以上的 `<p>` 段落）；沒有退回是 null。退回之後定位到時 `reason` 是 null，這一欄照樣記抓取的原因（已定 2026-12-05） |

規則：沒有路、街字尾的路名 A（「八德、復興路口」的 `八德`）只在它前面緊接著行政區（縣市、區鄉鎮）時才收；前面不是行政區就定位不到，寧可漏定、不定錯（已定 2026-12-05，Unit 5 審核 finding `f6ed5b0-4`）。

規則：路名 A 從左邊界到路、街字尾之間要剛好是路名的形狀——兩個字，後面只能接方位（東西南北）與中文數字（民族一、中山北、文心南五）；多出形狀以外的字就是規則不認得的左邊文字（「晚上中山路」的「晚上」），定位不到，不把它吃進路名。代價是三個字以上、不合這個形狀的路名 A（羅斯福路）一律漏定（已定 2026-12-05，Unit 5 審核 finding `f6ed5b0-1`）。
連接詞後面的路名 B 套同一個形狀（「中山路與附近民生路口」的 `附近民生路` 不收）；代價是三個字以上、不合形狀的 B（羅斯福路、哈爾濱街）一律漏定，11-08 頁面的參考集一致從 15 篇降到 12 篇、定錯維持 0（已定 2026-12-05）。
已知限制（A 與 B 都有）：路名本體是兩字、第二字是方位或數字（東一、河南、環南）時，左邊多出規則不認得的字也合形狀，會定錯——A 是多一個字（「出東一路」），方位接數字的（東一）連兩個字都會（「稍早東一路」）；B 左邊沒有邊界可切，多出的字照收（「附近東一路」「前方北一路」）。
形狀上分不開（「附近東一」跟「文心南五」同一個形狀），程式改不掉；常見的詞（指出、表示、說、晚上、早上、夜間、早晨、日前）列進切詞清單擋 A，沒列到的仍會。參考集的 `環南路` 在這一類，T022 的 Gate 會量到它（接受為已知限制，已定 2026-12-05，Unit 5 審核 finding `c88ee5a-1`；`test_known_limit_…` 鎖住一例）。

## 警方紀錄（police_event）

警政署逐案資料裡的一件事故，由每個當事者一列併成（鍵：發生日期＋發生時間＋發生地點）。

| 欄位 | 型別 | 說明 |
|---|---|---|
| `dataset` | `a1_realtime` \| `a2_monthly` \| `yearly` | 12818、13139、177136 |
| `period` | str | 資料裡最早到最晚的發生日期（`YYYY-MM-DD～YYYY-MM-DD`）；「最新的一期」是最晚的發生日期（提案，2026-12-06：月檔下載之後還會補齊，檔名看不出涵蓋到哪一天） |
| `date`、`time` | str | 發生日期、發生時間 |
| `place` | str | 發生地點原文（路口寫法「A / B」、路段門牌） |
| `lat`、`lon` | float | WGS84 |
| `fields` | dict[str, str] | A 軸用得到的現場欄位原值（道路型態、事故位置、號誌種類與動作、速限、分向設施、分道設施、路面、視距、光線） |
| `parties` | list[{`kind`, `action`, `cause`}] | 每個當事者的車種（`大類別/子類別`，子類別空就只寫大類別，例 `機車/普通重型`、`人/行人`；提案，2026-12-06）、行動狀態、個別肇因 |
| `main_cause` | str | 主要肇因研判 |
| `deaths`、`injuries` | int | 死亡、受傷人數 |

驗證：讀檔時缺任何一個要用的欄位就拒讀那一份，錯誤寫出缺了哪一欄（FR-012）。

## 比對結果（match）

一件事故對一份資料。

| 欄位 | 型別 | 說明 |
|---|---|---|
| `dataset` | 同上 | |
| `status` | `matched` \| `mismatched` \| `multiple` \| `no_record` | 對上、對不上、找到多件、尚無紀錄 |
| `checks` | dict[`date`\|`road`\|`vehicle`\|`casualty`, `ok`\|`differs`\|`unknown`] | 逐項的結果 |
| `candidates` | int | 日期與路名縮小之後的候選件數 |
| `event` | 警方紀錄 \| null | 只有 `matched` 有 |

路段不比對（已定 2026-12-06，Unit 7 審核 finding `aa3bd77-3`）：`location.level` 是 `segment` 的事故不比對任何資料，`matches` 是空的，事故記 `"match_skipped": "segment"`，不算進四種結果。

縮小候選（已定 2026-12-06）：同一天，發生地點含 `location.roads` 的每一條（路口兩條、路段一條）；`location.city` 或 `location.district` 不是 null 時，發生地點也要含它（取不到就不限）。
比對地名時台、臺視為同一個字（`roads` 已正規化成台，警政署資料寫臺）。
路名在發生地點裡要有左邊界（字串開頭、` / ` 之後，或緊接在縣、市、區、鄉、鎮、里、村之後）；沒有路、街、大道字尾的路名（`八德`），後面還要接著路名的尾巴，
不能是區名、里名的一部分（提案，2026-12-06，Unit 7 審核 finding `aa3bd77-1`：「信義、基隆路口」的 `信義` 被「信義區」滿足，接錯成另一個路口）。

車種與死傷只核新聞寫到的部分（已定 2026-12-06）：
- `casualty`：`deaths`、`injuries` 不是 null 的那幾個都跟紀錄相等是 `ok`，有一個不等是 `differs`，兩個都是 null 是 `unknown`。
- `vehicle`：`vehicles` 的每個車種詞照對照表都對得到紀錄某個當事者的車種是 `ok`，有一個對不到是 `differs`，`vehicles` 是空的是 `unknown`。

狀態怎麼來：

- 事故日期是 null → `mismatched`，不搜候選：`checks` 只有 `date: unknown`，`candidates` 是 0；歸「只有欄位未知」（已定 2026-12-06）。
- 日期晚於這份資料最新的一期 → `no_record`。
- 日期與路名縮小之後 0 件 → `mismatched`，`checks` 寫出是日期還是路名沒有。
- 1 件，四項都 `ok` → `matched`；有 `differs` 或 `unknown` → `mismatched`（`unknown` 不能當相符，Gate 是不接錯）。
  `mismatched` 在量測紀錄分兩個數（SC-003，已定 2026-12-05）：`checks` 有 `differs` 的是「有欄位不符」；沒有 `differs`、只有 `unknown` 的是「只有欄位未知」。
- 2 件以上 → `multiple`，不接；不看車種與死傷（已定 2026-12-06）。

Unit 7 實作時定的寫法（提案，2026-12-06，送審）：
- 定位不到的事故不比對，`matches` 是空的；原因已經在「定位不到」那一行。
- `checks` 只寫核過的項：0 件時，地點含路名（與縣市、區）的件存在但日期不同是 `{"date": "differs", "road": "ok"}`，連路名都沒有是 `{"road": "differs"}`；
  `multiple` 是 `{"date": "ok", "road": "ok"}`；`no_record` 是空的，`candidates` 是 0。
- `date`、`time`、`vehicles`、`deaths`、`injuries` 只在給了 `--police` 時才抽，沒給時事故的形狀跟片 2 相同。
- 被拒讀的那份資料不進 `matches` 與 `summary.match`，`run.police.<資料集>` 寫 `{"refused": "<原因>"}`。

Unit 7 第一輪審核之後加的寫法（提案，2026-12-06）：
- 日期：看的那段文字裡有推不出的日期寫法（「22日」這種不是「今／昨／前（N）日」的、「N月N日」、前晚、週X、上週、日前）就是未知，原句有這種寫法時不再退到全文；
  標題行尾巴的「 - <媒體名>」先去掉再找日期詞（finding `aa3bd77-2`：媒體名「NOWnews今日新聞」的「今日」被當成日期）。事故記 `date_reason`，寫出日期未知的原因。
- 事故日期早於那份資料最早的發生日期：那份記 `mismatched`，`checks` 只有 `date: unknown`，歸「只有欄位未知」（finding `aa3bd77-5`）。
- 死傷：數字在同一個分句、但沒緊貼死亡或受傷詞時，那個數是未知，不算 1（finding `aa3bd77-4`）。
- 頁尾：只有第一欄有值、而且第一欄不是四位數年度的列才是頁尾；只剩第一欄、第一欄是年度的列是截斷，照欄數不符拒讀（finding `aa3bd77-5`）。
- 併件時同一件裡死傷或主要肇因不一致，取第一列，event 記 `"conflict": true`（finding `aa3bd77-6`）。
- `date_reason`：`no_published`（沒有發布時間）、`bad_published`（發布時間讀不懂）、`no_date_word`（沒有日期詞）、`conflicting_dates`（日期詞衝突）、
  `no_such_day`（上個月沒有那一天）、`vague_date`（有推不出的日期寫法）；日期推得出時是 null。標題只去掉第一行最後一個「 - 」之後的字；「今日」後面接「新聞」不算日期詞。
- 死傷：同一分句裡沒緊貼死傷詞的人數全部是 1 時仍算 1，有 2 以上或「雙雙」才是未知；分句用「，。；！？」與換行切，不用頓號切；
  去年、今年以來、累計、統計這類詞所在的分句整句不看。
- 路名的左邊界也包括「與」：警方寫「A與B路口」時 B 緊接在「與」之後（約 7～8% 的件是這種寫法，Unit 7 量本機檔）。
- `match_skipped`（事故）與 `summary.match_skipped`（`{"segment": N}`）只在給了 `--police` 時出現。
- 已知限制（各有測試鎖住）：一條路是另一條巷的開頭時（`文化二路` 與 `文化二路18巷`），只寫巷的發生地點同時滿足兩條；沒有路尾的 `中正` 也對得到 `中正一路`；
  統計的詞在前一個分句時看不到（「今年以來，該路口已有3人死亡」算死亡 3）；原句有通訊社電頭（「台北22日電」）時日期是未知；
  兩個「一名」都不緊貼死亡詞時算死亡 1（「一名騎士與一名乘客送醫不治」），估少只會判成不符。

## 量測紀錄（measurement）

`scripts/measure_accident_site.py` 每次執行寫一份 JSON 加一份 `.md`，形狀見 `contracts/measure-cli.md`。`evaluation.md` 只摘數字與逐件判讀，原始輸出不進 repo。
