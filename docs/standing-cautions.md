# 常設提醒

不是待辦、也不會做完的注意事項：動到某一塊之前要先知道的事。待辦放 `specs/BACKLOG.md`，不放這裡。

2026-10-05 從 `specs/BACKLOG.md` 搬過來（GUB-011，BACKLOG 改成範本格式時）。每條標出原出處；
原節全文用 `git log -S "<原出處>" -p -- specs/BACKLOG.md` 撈回。

## CI 與測試

### 不要直接把整合測試加進 CI

原出處：GNS-001「CI gating」的 L2（PR #77／#78，2026-07-27）。

整合測試會寫正式 Supabase。直接開會分岔成兩條爛路——
不給憑證則測試 skip、拿到**假綠燈**（latent 失敗繼續躲著）；給憑證則**每個 PR 汙染正式資料庫**，
就是 2026-07-21 那件事乘以 N。

之後 PR #79 讓 `tests/integration/conftest.py` 對非本機主機 fail closed（GNS-002），本機要跑的步驟在
`CLAUDE.local.md`「測試」。

### 決策型測試：名稱與失敗訊息帶上決策出處與重開條件

原出處：同上（使用者提出的限制）。

把決策寫成測試**並不能讓決策免於腐朽**。有人為了改核心邏輯順手調整測試時，
若測試沒記錄「什麼絕對不能動」，約束會無聲死掉——而且對方會真心認為自己在修一個過時的測試。

本 repo 已有現成反例：`test_filter_attaches_category_and_score` 在有憑證環境長期 fail，
處理方式是標成 latent 繞過，**一個已經爛在原地的測試**。

所以：測試贏過註解的地方**只有一個**，是讓違反的那一刻可見；它不會讓決策變永久，
沒有東西能做到那件事。決定會不會腐朽的不是媒介，是**那個東西有沒有記錄自己的重開條件**。
因此若要寫「決策型測試」，測試名稱與失敗訊息 MUST 帶上決策出處與重開條件，
讓對方必須**自覺推翻一個決策**而不是**修一個壞掉的測試**。
結構性補強只有 CODEOWNERS／path-scoped required review——不是防止刪除，
只是讓沉默的那條路變貴。

## 選材與相關性 token 表

### 成本線：分群與選材在「每日零 AI」那一側

原出處：「機車事故熱點的關鍵字選材離題」（spec 012／PR #83）。

分群／選材目前在「每日零 AI」的純函數側。若用 LLM 判相關性會把成本推過那條線
——先想清楚能不能用純規則（token 白／黑名單＋來源降權）解掉大部分，把 LLM 留給真的難判的。

### `碾` ≠ `輾`：子字串規則對同義異形字是盲的

原出處：GNS-010「機車事故 require 表漏抓真事故」（PR #97）。

表裡有 **`碾`**，但台灣媒體慣用 **`輾`**——不同字，`碾` 抓不到 `輾`。
這類「同義異形字」是純子字串規則的系統性弱點，不是調參能解的個案。

### 不要直接把「車禍」加回 require 表

原出處：同上。

它是 T012 **刻意移除**的，`categories_traffic.yml`
的註解記著消融理由：獨撐 on-topic = 0（它抓到的 7 篇全有別的 token 也抓到），卻獨力製造
2 個 false positive（「車禍線上律師」是頻道名、「險釀車禍」是險象）。
把 `車禍` 加回來會同時撿回誤殺與撿回舊的 false positive，是走回頭路——**先讀那段註解再動手**。

## `auto_kb` 的測試

原出處：GNS-012「`auto_kb` 的 `call_gemini` 與 Step 4 寫入無測試」（PR #108）。

- `GEMINI_API_KEY` 那道閘**刻意留 fail-fast**（沒有金鑰就整支中止），不要在補測試時
  順手改成「靜靜跳過」——那會讓排程失敗變成無聲。
- `auto_kb.py` 的 Step 2 曾經有一個 `sys.exit(0)` 早退（沒有未知術語就結束）：Step 5 的職責會把
  未知集清空因而觸發它，修補永遠到不了；PR #103 改成只跳過 Gemini。重寫一份邏輯來乾跑的測試抓不到
  這種控制流 bug——**這正是當初要求「跑真 `main()` 而非重寫邏輯」的原因**。新測試一律走 `run_main`，
  不要另外乾跑某個函式。

## FFXIV 的 `articles.summary` 欄留著 `[[…]]`

原出處：2026-11-02 handoff 的 Open Question「`articles.summary` 欄的 `[[…]]`」（`GNS-20261026-fwz` 人工審時發現）；
Luke 同日裁示不修，記在這裡。

`upsert_articles`（`src/storage.py`）把 `analysis.summary` 複製一份寫進 `summary` 欄；auto-kb Step 5 只修補
`analysis`，不碰這一欄。所以這一欄停在寫入當下的樣子：未知術語的 `[[…]]` 標記留著，而且每週隨新文章增加。

目前沒有讀者看得到它。Worker 的 `normalizeRow`（週次 API：FFXIV 卡片、`q` 搜尋）、`feedItem`（RSS）與交通頁的
`trafficRow` 都寫成 `analysis.summary || summary`，前者空的時候才退回這一欄；Python 端讀這一欄的都只讀 traffic。

2026-11-02 對 prod 唯讀量測：FFXIV 599 篇，`analysis.summary` 空的 0 篇；`summary` 欄含 `[[` 的 27 篇
（id 163～5699，56 種詞），`analysis` 含 `[[` 的 0 篇。traffic 1697 篇的 `analysis` 全空、一律退回這一欄，
但欄裡沒有 `[[`。

動到下面任一處之前，先處理這一欄（讓 auto-kb Step 5 也修補它並回填，或讓讀者改讀 `analysis.summary`）：

- 新增讀 FFXIV `articles.summary` 的地方，或把既有讀者改成優先讀這一欄；
- 讓 FFXIV 的 `analysis.summary` 可能是空的（analyzer 的退回值、auto-kb 的修補）。

## Supabase schema

### 新表要在同一份 SQL 授權給 `service_role`

原出處：Supabase 官方通知（2026-10-20 收到）與 changelog 45329；2026-10-21 盤點本 repo；2026-12-22 對 prod 與本機測試庫唯讀讀回（spec 024 的 T009）。

通知寫的是 2026-10-30 起，`public` 裡新建的表不再自動授權給 Data API 的角色（`anon`／`authenticated`／`service_role`），
sequences 一併撤銷；既有的表不受影響。2026-12-22 量到這個專案還不是這樣：當天在 dashboard 的 SQL Editor 建的
`kb_review_queue`，三個角色都拿到完整授權，`pg_default_acl` 裡 `postgres` 在 `public` 的預設權限也還列著它們；
本機測試庫的同一張表也一樣。專案的 Data API 設定沒有查，之後會不會變成通知寫的樣子不知道，所以建表的 SQL 兩種情況都要顧到。
本 repo 的 Python、Actions、Worker 都經 Data API 以 `service_role` 存取：專案變成通知寫的樣子之後，新表少了授權會回 `42501 permission denied`；
照 2026-12-22 量到的樣子，漏寫 GRANT 的新表仍會自動拿到授權，不會失敗。

- 建表的 SQL 同一份寫 `grant select, insert, update, delete on public.<表> to service_role;`，
  先例是 `supabase_migrations/002_traffic_pipeline.sql`。`serial` 主鍵的 sequence 也要授權（`nextval` 需要 USAGE）。
- 同一份 SQL 寫 `revoke all on public.<表> from anon, authenticated;`（已定 2026-12-22），先例是
  `supabase_migrations/007_kb_review_queue.sql`。開了 RLS、沒有 policy 的表，用 `SUPABASE_KEY` 那一把 key 讀到的是 HTTP 200、0 列，
  不是錯誤，讀的程式分不出「表是空的」和「key 不對」：同一天用它數 `articles`、`hot_topic_reports`、
  `knowledge_base`，三張都回 0 列，service role 數得到列。量的只有這一把（它是哪個角色的 key 沒有記），`authenticated` 的 key 沒有量過。
  撤掉授權之後讀到的是 `42501 permission denied`（prod 用同一把 key 讀 `kb_review_queue` 是 HTTP 401；本機用 `SET ROLE anon` 驗過）。
  這三張既有的表對這兩個角色的授權由 `supabase_migrations/008_revoke_legacy_table_grants.sql` 撤掉（已定 2026-12-24；prod 2026-12-25 套用，
  同一把 key 讀這三張表從 0 列變成 HTTP 401、`42501`）。
- 只給 `service_role`。不要照通知信的範本也給 `anon`／`authenticated`：沒有任何元件用這兩個角色。
- **本機整合測試抓不到漏寫**：本機測試庫的預設權限（`pg_default_acl`）讓 `postgres` 建的新表自動授權給三個角色（2026-12-22 量），
  `scripts/setup_test_db.sh` 在所有 SQL 套用完之後又把 public 的每張表都授權給 `service_role`，所以漏寫 GRANT 的新表本機照樣會過。
  prod 照 2026-12-22 量到的樣子也不會失敗；專案變成通知寫的樣子之後，才會在 prod 第一次排程執行時失敗。漏寫 REVOKE 也看不出來：
  整合測試只用 service role 的 key。

### 建、搬 extension 或改型別所在的 schema 之後，接著跑 `NOTIFY pgrst, 'reload schema';`

原出處：2026-12-21 交通週報 run `50717900367` 的寫入失敗（`#280` 由此而來）；同日對 prod 唯讀查 `extensions.pgrst_ddl_watch()`。

PostgREST 靠 schema cache 認型別。Supabase 的 `extensions.pgrst_ddl_watch()` 只在部分 DDL（建表改表、建函式、建型別等）之後發 reload，
清單裡沒有 `CREATE EXTENSION`、`ALTER EXTENSION`。2026-12-20 pgvector 從 `public` 搬到 `extensions` 之後，cache 還記著 `public.vector`，
帶 `embedding` 欄的寫入以 `42704 type "public.vector" does not exist` 失敗，到 12-21 手動 `NOTIFY` 才恢復。

- 在 prod 建、搬 extension，或改型別所在的 schema，同一次操作接著跑 `NOTIFY pgrst, 'reload schema';`。
- 寫入出現 `type "public.<型別>" does not exist`（42704）時，先查 schema cache 重載過沒有，再查程式。
- 只有交通的寫入帶 `embedding`（daily 與週報都走 `src/storage.py` 的 `upsert_traffic_buffer`），這類失敗會先出現在交通；FFXIV 不帶這一欄。
