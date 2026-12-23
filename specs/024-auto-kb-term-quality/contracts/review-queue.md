# Contract: 待確認佇列、auto-kb 的寫法、確認腳本（片 2）

## migration 007

`supabase_migrations/007_kb_review_queue.sql`：建 `kb_review_queue`（欄位見 `data-model.md`），`status` 與 `origin` 用 CHECK 限定值，只授權 `service_role`、撤掉 `anon` 與 `authenticated`（專案的預設權限會授權給它們，已定 2026-12-22），開 RLS、不建 policy，最後 `NOTIFY pgrst, 'reload schema'`（`docs/standing-cautions.md`）。
`scripts/setup_test_db.sh` 的 FILES 加這一支。prod 在片 2 merge 之前手動套用並讀回。

## auto-kb（非不發布的跑法）

1. 讀 `knowledge_base`（jp、tw、notes、auto_generated）與 `kb_review_queue`；任一個讀不到就印錯誤並結束（不送模型、不修補）。
2. 從全部 FFXIV 文章收集標記；術語庫有的與 `IGNORED_MARKERS` 不算未知。
3. 未知詞裡，佇列狀態是 `suggested` 或 `rejected` 的不送模型；其餘送出（一次呼叫）。
4. 模型回答的每一項 upsert 成 `suggested`，帶建議欄位、`deviation_reason`、`suggested_run`；MUST NOT 寫 `knowledge_base`。
5. Step 5 修補只用術語庫有的詞（`known_jp`、`known_tw`、`IGNORED_MARKERS`、`TW_NORMALISATION`），模型這一次的回答不進對照表。
6. 修補後仍未解的詞 upsert 進佇列：沒有列的建成 `unresolved`；已有的只更新 `article_ids`、`updated_at`（`origin = migrated` 的列不更新 `article_ids`：那一欄是含舊譯名的文章，由 FR-014 推得）。佇列裡已在術語庫的詞刪掉；`origin = migrated` 的列只在它的 `jp_term` 是術語庫某一列的 `jp_term` 時才刪，只跟別列的譯名同字不刪（文章清單要留著）。
   狀態 `unresolved`、`origin = auto_kb`、而且這一次讀到的文章都不再帶這個標記的列也刪掉（已定 2026-12-22）；`suggested`、`rejected` 與遷移來的列不因為標記消失而刪。

不發布的跑法（`GARYU_RUN_MODE` 的兩級，`src/run_mode.py`）照現行不寫任何表，佇列的寫入印成「會寫」的計數。
標記消失的判斷只在正式執行做：不發布的跑法只讀這一次的輸出，不是全部文章，印一句說明這一項不判斷。

## auto-kb 的 log（字面，測試鎖住）

```text
讀到 FFXIV 文章 N 篇，其中帶標記 N 篇
發現未知術語 N 個：…
略過送模型：已有建議 N 個、已駁回 N 個
送模型 N 個；模型回答 N 個
待確認：新建建議 N 個；格式不合略過 N 個（逐項印原因）
佇列：未解 N 個（新增 N 個）；移除已收錄 N 個；移除標記已消失 N 個
修補：N 篇（只用術語庫已有的詞）
```

每一條不做的路徑（讀不到表、沒有未知詞、模型沒回答、全部已有建議）各印一句原因。

- 「讀到 FFXIV 文章 N 篇」只在正式執行印：讀到 0 篇與「有文章、都沒有標記」在佇列那一行長得一樣，靠這一行分開。
- 「未解 N 個」數的是修補後文章裡還帶標記的詞（已有建議、已駁回、這一次新建建議的都算），跟結尾「N 個術語仍待審查」是同一個數；不是 `status = unresolved` 的列數。
- 兩個「移除」數的是實際刪掉的列：刪除時沒有符合的列（讀佇列之後被改過或已不在）印一句、不算進去。寫入與移除失敗的句子帶是哪一條路（新增、更新、已收錄、標記已消失）。

## 確認腳本 `scripts/kb_review.py`

```text
python scripts/kb_review.py --target prod list
python scripts/kb_review.py --target prod confirm <jp_term> [--tw <譯名>] [--note <一句>]
python scripts/kb_review.py --target prod reject <jp_term>
python scripts/kb_review.py --target prod migrate --since 2026-12-20T12:00:00Z [--apply]
```

- `--target` 必填：`prod` 要求主機是 `*.supabase.co`，`local` 要求 `127.0.0.1:54331`；對不上就拒跑，不退回預設（`test-write-destination`）。
  `prod` 只讀 repo 根目錄 `.env` 的 `SUPABASE_URL` 與 `SUPABASE_SERVICE_ROLE_KEY`；`local` 只讀 `.env.test.local` 的 `SUPABASE_TEST_URL` 與 `SUPABASE_TEST_SERVICE_ROLE_KEY`（`scripts/setup_test_db.sh` 產生）。缺變數就拒跑，不拿另一組代替。值照字面讀：寫成 `${別的變數}` 的不代入，否則拿到的會是同一個檔的別的鍵或行程環境的值。
- `confirm`：寫一列 `knowledge_base`（`auto_generated = false`；notes 是建議的 notes，加「<日期> 確認」與 `--note`），刪佇列那一列，讀回兩邊。
  `origin = migrated` 且譯名改過時，印出 `article_ids`，提醒那幾篇的舊譯名要另外處理。印一句「修補要再跑一次 auto-kb」。
  順序：先寫 `knowledge_base` 並讀回，才刪佇列那一列並讀回；任何一步失敗就停、印是哪一步，前面已經寫進去的不收回（佇列那一列沒刪到時，下一次 auto-kb 會把它當已收錄移除）。
  沒有建議的列（`unresolved`、`rejected`）要給 `--tw` 才能確認；`jp_term` 已經在 `knowledge_base` 就拒絕，不覆寫。
- `reject`：把狀態改成 `rejected`、清掉建議欄位，讀回。
- `migrate`：選 `auto_generated = true` 且 `created_at` 晚於 `--since` 的列；不帶 `--apply` 只列出；帶了才搬進佇列（`suggested`、`origin = migrated`、`article_ids` 是含該譯名的文章）並從 `knowledge_base` 刪掉。
  每一列的順序：先寫佇列並讀回，才刪 `knowledge_base` 那一列並讀回；第一個失敗就停、印是哪一列的哪一步，已經搬完的列留在佇列，重跑時不重複搬。
  「含該譯名」是字串比對（文章 `analysis` 的 JSON 文字裡出現那個譯名）：短的譯名會連含那幾個字的別的詞一起配到（單字「光」配到「日光浴」），配到哪幾篇在不帶 `--apply` 的列出看得到；要不要設長度下限未定。空白的譯名不配任何文章。
  佇列已經有那個詞時不算一次失敗，在任何寫入之前判定：同內容的遷移列（上一次停在兩次寫入之間）接著做完，更新 `article_ids` 再刪 `knowledge_base` 那一列；內容、狀態或來源不同的不搬並印原因，其餘照搬，帶 `--apply` 時 exit 1（不帶時 exit 0）。
