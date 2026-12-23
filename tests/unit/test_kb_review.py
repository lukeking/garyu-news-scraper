"""確認腳本 scripts/kb_review.py（spec 024 FR-008、FR-014）：跑真的 main()，只換資料庫的 client 與 .env 所在的目錄。
假 DB 照真的 client 的行為：讀取只回指名的欄、刪除回被刪的列、沒有篩選條件的更新與刪除一律拒絕、upsert 蓋掉同一個詞的列。"""
import copy
import os
import re
import sys
from datetime import datetime
from types import SimpleNamespace

import pytest

_REPO = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, _REPO)
sys.path.insert(0, os.path.join(_REPO, "scripts"))

import auto_kb  # noqa: E402
import kb_review  # noqa: E402

KB, QUEUE = "knowledge_base", "kb_review_queue"
KEYS = {KB: "jp_term", QUEUE: "jp_term", "articles": "id"}
PROD_URL, LOCAL_URL = "https://example.supabase.co", "http://127.0.0.1:54331"
FAKE_KEY = "fake-not-a-real-key"
SINCE = "2026-12-20T12:00:00Z"
RERUN = "[kb_review] 修補要再跑一次 auto-kb"
QUEUE_COLUMNS = ("jp_term", "status", "suggested_tw", "en_term", "category", "notes", "deviation_reason", "origin",
                 "article_ids", "suggested_run", "created_at", "updated_at")


class _Query:
    def __init__(self, db, table, op, payload=None, cols=()):
        self.db, self.table, self.op, self.payload, self.cols = db, table, op, payload, cols
        self.filters, self.after, self.order_col, self.window = {}, [], None, slice(0, 1000)

    def eq(self, col, val):
        self.filters[col] = val
        return self

    def gt(self, col, val):
        self.after.append((col, lambda at: at > datetime.fromisoformat(val)))
        return self

    def gte(self, col, val):
        self.after.append((col, lambda at: at >= datetime.fromisoformat(val)))
        return self

    def order(self, col):
        self.order_col = col
        return self

    def range(self, start, end):
        self.window = slice(start, min(end + 1, start + 1000))
        return self

    def matches(self, row):
        return (all(row.get(c) == v for c, v in self.filters.items())
                and all(ok(datetime.fromisoformat(row[c])) for c, ok in self.after))

    def execute(self):
        return SimpleNamespace(data=self.db.run(self))


class _DB:
    """fails、ignored 收 (表, 動作, 詞) 或第幾個呼叫（從 0 起）：前者丟例外，後者接受寫入但什麼都沒存。"""

    def __init__(self, kb, queue, articles, fails, ignored, between):
        self.rows = {KB: copy.deepcopy(list(kb)), QUEUE: copy.deepcopy(list(queue)),
                     "articles": [{"content_type": "ffxiv", **a} for a in copy.deepcopy(list(articles))]}
        self.fails, self.ignored, self.between, self.calls = set(fails), set(ignored), between or {}, []

    def table(self, name):
        return SimpleNamespace(
            select=lambda cols: _Query(self, name, "select", cols=[c.strip() for c in cols.split(",")]),
            insert=lambda row: _Query(self, name, "insert", row),
            upsert=lambda row: _Query(self, name, "upsert", row),
            update=lambda patch: _Query(self, name, "update", patch),
            delete=lambda: _Query(self, name, "delete"),
        )

    def run(self, q):
        key = KEYS[q.table]
        call = (q.table, q.op, q.payload[key] if q.op in ("insert", "upsert") else q.filters.get(key))
        marks = {call, len(self.calls)}
        self.calls.append(call)
        self.between.get(call, lambda rows: None)(self.rows)  # 這個呼叫之前，別人改了資料
        if marks & self.fails:
            raise RuntimeError("模擬失敗")
        rows = self.rows[q.table]
        hit = [r for r in rows if q.matches(r)]
        if q.op == "select":
            assert q.filters.get(key) or q.order_col, "沒有排序的整表讀取，分頁會漏列"
            page = (sorted(hit, key=lambda r: r[q.order_col]) if q.order_col else hit)[q.window]
            return copy.deepcopy([{c: r[c] for c in q.cols} for r in page])
        if q.op not in ("insert", "upsert"):
            assert q.filters.get(key), "沒有指名哪一個詞的更新或刪除會動到整張表"
        if marks & self.ignored:
            return []
        if q.op == "delete":
            self.rows[q.table] = [r for r in rows if r not in hit]
        elif q.op == "update":
            for r in hit:
                r.update(copy.deepcopy(q.payload))
        else:
            same = [r for r in rows if r[key] == q.payload[key]]
            if same and q.op == "insert":
                raise RuntimeError("23505 duplicate key")
            for r in same:
                rows.remove(r)
            hit = [self._new(q.table, q.payload)]
            rows.extend(hit)
        return copy.deepcopy(hit)

    @staticmethod
    def _new(table, payload):
        if table == KB:
            assert "id" not in payload, "id 由資料庫產生"
            assert None not in payload.values(), "knowledge_base 的欄全部 NOT NULL"
            return _kb(**copy.deepcopy(payload))
        return {**dict.fromkeys(QUEUE_COLUMNS), **copy.deepcopy(payload)}


def _kb(jp_term, tw_term, created_at="2026-12-21T06:00:00+00:00", auto_generated=False, **extra):
    return {"jp_term": jp_term, "tw_term": tw_term, "en_term": "", "category": "", "notes": "",
            "auto_generated": auto_generated, "created_at": created_at, **extra}


def _auto(jp_term, tw_term, **extra):
    return _kb(jp_term, tw_term, auto_generated=True, **extra)


def _queued(jp_term, status="suggested", origin="auto_kb", **extra):
    return {**dict.fromkeys(QUEUE_COLUMNS), "jp_term": jp_term, "status": status, "origin": origin, "article_ids": [3, 5],
            "updated_at": "舊", **extra}


OMEGA = _queued("オメガ", suggested_tw="歐米茄", en_term="Omega", category="副本", notes="一句說明",
                deviation_reason="玩家俗稱", suggested_run="123")
MOVED = _queued("ペット", origin="migrated", suggested_tw="寵物", en_term="Pet", category="系統", notes="說明。", article_ids=[7, 9])
OTHER = _queued("別的詞", suggested_tw="別的譯名")


def _env(path, **values):
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")


@pytest.fixture
def h(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(kb_review, "_REPO", str(tmp_path))
    monkeypatch.setattr(kb_review, "_today", lambda: "2026-12-22")
    for name in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_KEY", "SUPABASE_TEST_URL",
                 "SUPABASE_TEST_SERVICE_ROLE_KEY"):
        monkeypatch.delenv(name, raising=False)
    h = SimpleNamespace(db=None, clients=[], code=None, out=[], err="", env=tmp_path / ".env",
                        test_env=tmp_path / ".env.test.local")
    _env(h.test_env, SUPABASE_TEST_URL=LOCAL_URL, SUPABASE_TEST_SERVICE_ROLE_KEY=FAKE_KEY)

    def create_client(url, key):
        h.clients.append((url, key))
        return h.db

    monkeypatch.setitem(sys.modules, "supabase", SimpleNamespace(create_client=create_client))

    def run(*argv, target="local", kb=(), queue=(), articles=(), fails=(), ignored=(), between=None):
        h.db = _DB(kb, queue, articles, fails, ignored, between)
        h.clients.clear()
        capsys.readouterr()
        try:
            h.code = kb_review.main(["--target", target, *argv])
        except SystemExit as exc:
            h.code = exc.code
        captured = capsys.readouterr()
        h.out, h.err = captured.out.splitlines(), captured.err
        return h.out

    h.run = run
    return h


def _terms(h, table):
    return {r["jp_term"]: r for r in h.db.rows[table]}


def _writes(h):
    return [c for c in h.db.calls if c[1] != "select"]


def _refused(h, line):
    assert h.code == 2
    assert h.out[-1] == "[kb_review] 拒絕：" + line
    assert h.db is None or _writes(h) == []


# ── 目的地 ─────────────────────────────────────────────────────

@pytest.mark.parametrize("target, url", [
    ("prod", "http://127.0.0.1:54331"), ("prod", "https://supabase.co.example.com"), ("prod", "https://xsupabase.co"),
    ("local", PROD_URL), ("local", "http://127.0.0.1:54321"), ("local", "http://127.0.0.1"),
    ("local", "http://192.168.0.2:54331"), ("local", "http://127.0.0.1:port"),
])
def test_a_host_that_does_not_belong_to_the_target_is_refused(h, target, url):
    _env(h.env, SUPABASE_URL=url, SUPABASE_SERVICE_ROLE_KEY=FAKE_KEY)
    _env(h.test_env, SUPABASE_TEST_URL=url, SUPABASE_TEST_SERVICE_ROLE_KEY=FAKE_KEY)
    h.run("list", target=target)
    want = {"prod": "*.supabase.co", "local": "127.0.0.1:54331"}[target]
    _refused(h, f"--target {target} 要求主機是 {want}，設定指向 {url.split('//')[1]}")
    assert h.clients == []


@pytest.mark.parametrize("target", ["prod", "local"])
def test_a_url_that_cannot_be_read_is_refused(h, target):
    _env(h.env, SUPABASE_URL="http://[bad", SUPABASE_SERVICE_ROLE_KEY=FAKE_KEY)
    _env(h.test_env, SUPABASE_TEST_URL="http://[bad", SUPABASE_TEST_SERVICE_ROLE_KEY=FAKE_KEY)
    h.run("list", target=target)
    assert (h.code, h.clients) == (2, [])
    assert h.out[-1].endswith("設定指向 （讀不懂的網址）")


@pytest.mark.parametrize("target, url", [("prod", PROD_URL), ("local", LOCAL_URL)])
def test_the_matching_host_connects_with_that_targets_variables(h, target, url):
    _env(h.env, SUPABASE_URL=PROD_URL, SUPABASE_SERVICE_ROLE_KEY="fake-prod")
    _env(h.test_env, SUPABASE_TEST_URL=LOCAL_URL, SUPABASE_TEST_SERVICE_ROLE_KEY="fake-local")
    out = h.run("list", target=target)
    assert (h.code, h.clients) == (0, [(url, f"fake-{target}")])
    assert out[0] == f"[kb_review] 目標：{target}（{url.split('//')[1]}）"


@pytest.mark.parametrize("target, missing, name", [
    ("prod", "SUPABASE_URL", ".env"), ("prod", "SUPABASE_SERVICE_ROLE_KEY", ".env"),
    ("local", "SUPABASE_TEST_URL", ".env.test.local"), ("local", "SUPABASE_TEST_SERVICE_ROLE_KEY", ".env.test.local"),
])
def test_a_missing_variable_is_refused_and_nothing_else_stands_in(h, monkeypatch, target, missing, name):
    """別的來源都給會通過檢查的值：另一組變數、同一個檔裡的舊鍵、行程的環境變數。"""
    url = {"prod": PROD_URL, "local": LOCAL_URL}[target]
    values = dict.fromkeys(("SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_TEST_SERVICE_ROLE_KEY", "SUPABASE_KEY"), FAKE_KEY)
    values |= {"SUPABASE_URL": url, "SUPABASE_TEST_URL": url}
    monkeypatch.setenv(missing, values.pop(missing))
    _env(h.env, **values)
    _env(h.test_env, **values)
    h.run("list", target=target)
    _refused(h, f"{name} 缺 {missing}")
    assert h.clients == []


@pytest.mark.parametrize("stand_in", ["同一個檔的另一個鍵", "行程的環境變數"])
@pytest.mark.parametrize("target", ["prod", "local"])
def test_a_value_that_points_at_another_variable_is_not_followed(h, monkeypatch, target, stand_in):
    """`${名字}` 照字面讀，不代入別處的值：代入之後拿到的就不是那個變數自己的值。"""
    url = {"prod": PROD_URL, "local": LOCAL_URL}[target]
    values = {"SUPABASE_URL": url, "SUPABASE_TEST_URL": url}
    if stand_in == "行程的環境變數":
        monkeypatch.setenv("SUPABASE_KEY", "fake-from-the-process")
    else:
        values = {"SUPABASE_KEY": "fake-from-the-same-file", **values}
    values |= dict.fromkeys(("SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_TEST_SERVICE_ROLE_KEY"), "${SUPABASE_KEY}")
    _env(h.env, **values)
    _env(h.test_env, **values)
    h.run("list", target=target)
    assert h.clients == [(url, "${SUPABASE_KEY}")]


@pytest.mark.parametrize("target, host, line", [
    ("prod", "example.supabase.co", "[kb_review] 目標：prod（example.supabase.co）"),
    ("local", "192.168.0.2:54331", "[kb_review] 拒絕：--target local 要求主機是 127.0.0.1:54331，設定指向 192.168.0.2:54331"),
])
def test_credentials_inside_the_url_are_never_printed(h, target, host, line):
    url = f"https://nobody:not-a-password@{host}"
    _env(h.env, SUPABASE_URL=url, SUPABASE_SERVICE_ROLE_KEY=FAKE_KEY)
    _env(h.test_env, SUPABASE_TEST_URL=url, SUPABASE_TEST_SERVICE_ROLE_KEY=FAKE_KEY)
    out = h.run("list", target=target)
    assert line in out
    assert not [ln for ln in out if "nobody" in ln or "not-a-password" in ln]


def test_target_is_required(h):
    with pytest.raises(SystemExit) as exc:
        kb_review.main(["list"])
    assert exc.value.code == 2


# ── confirm ────────────────────────────────────────────────────

def test_confirm_takes_the_suggestion_as_it_is(h):
    out = h.run("confirm", "オメガ", queue=[OMEGA, OTHER])
    assert h.code == 0
    assert h.db.rows[KB] == [_kb("オメガ", "歐米茄", en_term="Omega", category="副本", notes="一句說明。2026-12-22 確認。")]
    assert h.db.rows[QUEUE] == [OTHER]
    assert out[1:] == ["[kb_review] 已寫入 knowledge_base 並讀回：オメガ → 歐米茄（notes：一句說明。2026-12-22 確認。）",
                       "[kb_review] 已從佇列移除並讀回：オメガ", RERUN]
    assert h.db.calls == [(QUEUE, "select", "オメガ"), (KB, "select", "オメガ"), (KB, "insert", "オメガ"),
                          (KB, "select", "オメガ"), (QUEUE, "delete", "オメガ"), (QUEUE, "select", "オメガ")]


def test_confirm_with_another_translation_and_a_note(h):
    out = h.run("confirm", "オメガ", "--tw", " 奧米加 ", "--note", "官方補丁說明", queue=[OMEGA])
    assert h.code == 0
    [row] = h.db.rows[KB]
    assert (row["tw_term"], row["notes"]) == ("奧米加", "一句說明。2026-12-22 確認。官方補丁說明。")
    assert not [ln for ln in out if "舊譯名" in ln], "auto_kb 的列沒有舊譯名"


@pytest.mark.parametrize("notes, written", [
    ("第一句。第二句。", "第一句。第二句。2026-12-22 確認。"), (None, "2026-12-22 確認。"), ("  ", "2026-12-22 確認。")])
def test_the_confirmation_record_never_joins_the_suggestions_sentence(h, notes, written):
    h.run("confirm", "オメガ", queue=[{**OMEGA, "notes": notes}])
    assert h.db.rows[KB][0]["notes"] == written


@pytest.mark.parametrize("argv, shown", [((), False), (("--tw", "寵物"), False), (("--tw", "召喚獸"), True)])
def test_a_migrated_row_with_a_changed_translation_lists_its_articles(h, argv, shown):
    out = h.run("confirm", "ペット", *argv, queue=[MOVED])
    line = "[kb_review] 譯名改過：文章裡的舊譯名「寵物」auto-kb 不會換，要另外處理；含舊譯名的文章 2 篇：7, 9"
    assert h.code == 0
    assert [ln for ln in out if "舊譯名" in ln] == ([line] if shown else [])


def test_a_rejected_migrated_row_still_lists_its_articles(h):
    out = h.run("confirm", "ペット", "--tw", "召喚獸", queue=[_queued("ペット", "rejected", "migrated", article_ids=[7])])
    assert ("[kb_review] 譯名改過：文章裡的舊譯名（駁回時已清掉）auto-kb 不會換，要另外處理；"
            "含舊譯名的文章 1 篇：7") in out


@pytest.mark.parametrize("call", [(KB, "insert", "ペット"), 3, (QUEUE, "delete", "ペット")])
def test_the_article_list_is_printed_whichever_step_fails(h, call):
    """佇列那一列之後會被 auto-kb 移除，清單只剩這一次看得到。"""
    out = h.run("confirm", "ペット", "--tw", "召喚獸", queue=[MOVED], fails=[call])
    assert h.code == 1
    assert [ln for ln in out if ln.endswith("含舊譯名的文章 2 篇：7, 9")]


@pytest.mark.parametrize("status", [s for s in auto_kb.QUEUE_STATUSES if s != "suggested"])
def test_a_row_without_a_suggestion_needs_a_translation(h, status):
    # 建議欄位故意留著值：看的是狀態，不是欄位剛好空
    row = {**OMEGA, "status": status}
    h.run("confirm", "オメガ", queue=[row])
    _refused(h, f"「オメガ」沒有譯名可寫（狀態 {status}），用 --tw 給譯名")
    h.run("confirm", "オメガ", "--tw", "奧米加", queue=[_queued("オメガ", status)])
    assert h.code == 0
    assert h.db.rows[KB] == [_kb("オメガ", "奧米加", notes="2026-12-22 確認。")]


@pytest.mark.parametrize("argv, tw", [(("--tw", "  "), "歐米茄"), ((), None), ((), " ")])
def test_a_blank_translation_is_refused(h, argv, tw):
    h.run("confirm", "オメガ", *argv, queue=[{**OMEGA, "suggested_tw": tw}])
    _refused(h, "「オメガ」沒有譯名可寫（狀態 suggested），用 --tw 給譯名")


def test_a_term_already_in_the_knowledge_base_is_not_overwritten(h):
    h.run("confirm", "オメガ", "--tw", "奧米加", queue=[OMEGA], kb=[_kb("オメガ", "人工譯名")])
    _refused(h, "「オメガ」已經在 knowledge_base（譯名 人工譯名），不覆寫")


def test_a_term_someone_else_writes_after_the_check_is_not_overwritten(h):
    """別人的列在存在檢查之後、寫入之前出現。看那一列的內容：upsert 會不報錯就蓋掉它。"""
    theirs = _kb("オメガ", "別人剛寫的譯名")
    late = dict.fromkeys([(KB, "insert", "オメガ"), (KB, "upsert", "オメガ")], lambda rows: rows[KB].append(copy.deepcopy(theirs)))
    out = h.run("confirm", "オメガ", queue=[OMEGA], between=late)
    assert (h.db.rows[KB], h.db.rows[QUEUE]) == ([theirs], [OMEGA])
    assert (h.code, out[-1]) == (1, "[kb_review] 停在「寫 knowledge_base」：23505 duplicate key")


@pytest.mark.parametrize("argv", [("confirm", "沒有的詞", "--tw", "譯名"), ("reject", "沒有的詞")])
def test_a_term_that_is_not_in_the_queue_is_refused(h, argv):
    h.run(*argv, queue=[OMEGA])
    _refused(h, "佇列沒有「沒有的詞」")


def test_a_failed_insert_leaves_the_queue_row(h):
    out = h.run("confirm", "オメガ", queue=[OMEGA], fails=[(KB, "insert", "オメガ")])
    assert h.code == 1
    assert out[-1] == "[kb_review] 停在「寫 knowledge_base」：模擬失敗"
    assert (h.db.rows[KB], h.db.rows[QUEUE]) == ([], [OMEGA])


def test_a_failed_queue_delete_says_the_term_was_already_written(h):
    out = h.run("confirm", "オメガ", queue=[OMEGA], fails=[(QUEUE, "delete", "オメガ")])
    assert h.code == 1
    assert out[-2:] == ["[kb_review] knowledge_base 已經寫入，沒有收回；佇列那一列還在的話，下一次 auto-kb 會當已收錄移除",
                        "[kb_review] 停在「刪佇列那一列」：模擬失敗"]
    assert list(_terms(h, KB)) == ["オメガ"]


def test_a_write_that_was_not_stored_fails_the_read_back(h):
    out = h.run("confirm", "オメガ", queue=[OMEGA], ignored=[(KB, "insert", "オメガ")])
    assert (h.code, h.db.rows[QUEUE]) == (1, [OMEGA])
    assert out[-1] == "[kb_review] 停在「讀回 knowledge_base」：跟寫入的不一樣（None）"
    out = h.run("confirm", "オメガ", queue=[OMEGA], ignored=[(QUEUE, "delete", "オメガ")])
    assert (h.code, out[-1]) == (1, "[kb_review] 停在「讀回佇列」：那一列還在")


# ── reject ─────────────────────────────────────────────────────

def test_reject_clears_the_suggestion_and_keeps_the_rest(h):
    out = h.run("reject", "オメガ", queue=[OMEGA, OTHER])
    assert h.code == 0
    row = _terms(h, QUEUE)["オメガ"]
    assert row.pop("updated_at") != "舊"
    want = {**OMEGA, "status": "rejected", "suggested_tw": None, "en_term": None, "category": None, "notes": None,
            "deviation_reason": None}
    del want["updated_at"]
    assert row == want
    assert _terms(h, QUEUE)["別的詞"] == OTHER
    assert out[1:] == ["[kb_review] 已駁回並讀回：オメガ（原本的建議：歐米茄）"]


def test_a_rejection_that_was_not_stored_fails_the_read_back(h):
    out = h.run("reject", "オメガ", queue=[OMEGA], ignored=[(QUEUE, "update", "オメガ")])
    assert h.code == 1
    assert out[-1].startswith("[kb_review] 停在「讀回佇列」：跟寫入的不一樣（")


def test_every_queue_column_is_either_cleared_by_reject_or_kept_on_purpose():
    with open(os.path.join(_REPO, "supabase_migrations", "007_kb_review_queue.sql"), encoding="utf-8") as f:
        body = f.read().split("kb_review_queue (", 1)[1].split("\n);", 1)[0]
    columns = re.findall(r"^  (\w+) ", body, re.M)
    assert sorted(columns) == sorted(QUEUE_COLUMNS), "假 DB 的欄位要跟 migration 一樣"
    kept = {"jp_term", "status", "origin", "article_ids", "suggested_run", "created_at", "updated_at"}
    assert set(kb_review.SUGGESTION_FIELDS) == set(columns) - kept
    answered = {"suggested_tw" if f == "tw_term" else f for f in auto_kb._ANSWER_FIELDS} - {"jp_term"}
    assert set(kb_review.SUGGESTION_FIELDS) == answered, "模型給的每一欄都要清"


def test_the_state_values_are_the_ones_auto_kb_writes():
    assert (kb_review.SUGGESTED, kb_review.REJECTED) == (auto_kb._SUGGESTED, auto_kb._REJECTED)
    assert kb_review.MIGRATED == auto_kb._MIGRATED
    assert set(auto_kb.QUEUE_STATUSES) == {"unresolved", "suggested", "rejected"}
    assert set(auto_kb.QUEUE_ORIGINS) == {"auto_kb", "migrated"}


# ── list ───────────────────────────────────────────────────────

def test_list_shows_every_row(h):
    out = h.run("list", queue=[OMEGA, _queued("ララ", "unresolved", article_ids=None), MOVED, _queued("ンン", "rejected")])
    assert h.code == 0
    assert out[1:] == [
        "  • オメガ｜suggested｜auto_kb｜文章 2 篇｜建議：歐米茄（en_term：Omega、category：副本、notes：一句說明、偏離理由：玩家俗稱）",
        "  • ペット｜suggested｜migrated｜文章 2 篇｜建議：寵物（en_term：Pet、category：系統、notes：說明。、偏離理由：無）",
        "  • ララ｜unresolved｜auto_kb｜文章 0 篇｜沒有建議",
        "  • ンン｜rejected｜auto_kb｜文章 2 篇｜沒有建議",
        "[kb_review] 佇列共 4 筆",
    ]
    assert _writes(h) == []


@pytest.mark.parametrize("origin", auto_kb.QUEUE_ORIGINS)
@pytest.mark.parametrize("status", auto_kb.QUEUE_STATUSES)
def test_list_names_each_status_and_origin(h, status, origin):
    assert f"  • 詞｜{status}｜{origin}｜文章 2 篇｜" in "\n".join(h.run("list", queue=[_queued("詞", status, origin)]))


def test_an_empty_queue_says_so(h):
    assert h.run("list")[1:] == ["[kb_review] 佇列是空的"]
    assert h.code == 0


def test_list_reads_past_the_page_limit(h):
    out = h.run("list", queue=[_queued(f"詞{i:04d}") for i in range(1001)])
    assert out[-1] == "[kb_review] 佇列共 1001 筆"


# ── migrate ────────────────────────────────────────────────────

PET = _auto("ペット", "寵物", en_term="Pet", category="系統", notes="說明。", created_at="2026-12-20T12:00:00.000001+00:00")
MOUNT = _auto("マウント", "坐騎")
ARTICLES = [{"id": 9, "analysis": {"summary": "寵物與坐騎"}}, {"id": 7, "analysis": {"tags": ["寵物"]}}, {"id": 8, "analysis": None},
            {"id": 6, "analysis": {"summary": "寵物"}, "content_type": "traffic"}]
PET_LINE = "  • ペット → 寵物｜收錄 2026-12-20T12:00:00.000001+00:00｜含這個譯名的文章 2 篇：7, 9"
MOUNT_LINE = "  • マウント → 坐騎｜收錄 2026-12-21T06:00:00+00:00｜含這個譯名的文章 1 篇：9"
MANUAL = _kb("人工", "人工譯名")
OLD = [_auto("界線上", "甲", created_at="2026-12-20T12:00:00+00:00"),
       _auto("界線上別的時區", "乙", created_at="2026-12-20T20:00:00+08:00"),
       _auto("審過的", "丙", created_at="2026-12-20T11:59:59+00:00")]
PET_MOVED = {**dict.fromkeys(QUEUE_COLUMNS), "jp_term": "ペット", "status": "suggested", "origin": "migrated", "suggested_tw": "寵物",
             "en_term": "Pet", "category": "系統", "notes": "說明。", "article_ids": [7, 9]}


def _migrate(h, *argv, **data):
    return h.run("migrate", "--since", SINCE, *argv, **{"kb": [MOUNT, PET, MANUAL, *OLD], "articles": ARTICLES, **data})


def test_migrate_without_apply_lists_the_rows_and_writes_nothing(h):
    out = _migrate(h)
    assert h.code == 0
    assert out[1:] == [PET_LINE, MOUNT_LINE, "[kb_review] 乾跑：要搬 2 列、不搬 0 列，沒有寫入；加 --apply 才搬"]
    assert _writes(h) == []


def test_migrate_moves_the_selected_rows_one_by_one(h):
    out = _migrate(h, "--apply")
    assert h.code == 0
    assert _terms(h, QUEUE)["ペット"] == PET_MOVED
    assert (_terms(h, QUEUE)["マウント"]["article_ids"], len(h.db.rows[QUEUE])) == ([9], 2)
    assert h.db.rows[KB] == [MANUAL, *OLD]
    assert out[1:] == [PET_LINE, MOUNT_LINE, "[kb_review] 已搬進佇列並讀回：ペット", "[kb_review] 已搬進佇列並讀回：マウント",
                       "[kb_review] 搬完 2 列、不搬 0 列"]
    start = h.db.calls.index((QUEUE, "insert", "ペット"))
    assert h.db.calls[start:start + 4] == [(QUEUE, "insert", "ペット"), (QUEUE, "select", "ペット"),
                                           (KB, "delete", "ペット"), (KB, "select", "ペット")]


@pytest.mark.parametrize("since, selected", [("2026-12-20T12:00:00Z", 1), ("2026-12-20T20:00:00+08:00", 1),
                                             ("2026-12-20T11:59:59.999999Z", 3)])
def test_since_is_compared_as_an_instant(h, since, selected):
    out = h.run("migrate", "--since", since, kb=[PET, *OLD])
    assert out[-1] == f"[kb_review] 乾跑：要搬 {selected} 列、不搬 0 列，沒有寫入；加 --apply 才搬"


@pytest.mark.parametrize("argv", [(), ("--since", "2026-12-20"), ("--since", "2026-12-20T12:00:00"), ("--since", "昨天")])
def test_since_must_be_a_timestamp_with_a_timezone(h, argv):
    h.run("migrate", *argv, "--apply", kb=[PET])
    assert (h.code, h.clients) == (2, [])
    assert "--since" in h.err


def test_a_translation_with_json_escapes_is_still_found(h):
    out = h.run("migrate", "--since", SINCE, kb=[_auto("詞", '甲"乙')], articles=[{"id": 1, "analysis": {"summary": '有甲"乙'}}])
    assert out[1].endswith("含這個譯名的文章 1 篇：1")


@pytest.mark.parametrize("tw", ["", " "])
def test_a_blank_translation_matches_no_article(h, tw):
    """空字串是每一段文字的子字串，一個空白也在每一篇的 JSON 裡。"""
    out = h.run("migrate", "--since", SINCE, "--apply", kb=[_auto("詞", tw)], articles=ARTICLES)
    assert out[1].endswith("含這個譯名的文章 0 篇：（無）")
    assert _terms(h, QUEUE)["詞"]["article_ids"] == []


def test_articles_past_the_page_limit_are_searched(h):
    articles = [{"id": i, "analysis": {}} for i in range(1, 1001)] + [{"id": 1001, "analysis": {"summary": "寵物"}}]
    out = h.run("migrate", "--since", SINCE, kb=[PET], articles=articles)
    assert out[1].endswith("含這個譯名的文章 1 篇：1001")


def test_a_second_run_moves_nothing_again(h):
    _migrate(h, "--apply")
    kb, queue = h.db.rows[KB], h.db.rows[QUEUE]
    out = _migrate(h, "--apply", kb=kb, queue=queue)
    assert (h.code, out[1:], _writes(h)) == (0, ["[kb_review] 搬完 0 列、不搬 0 列"], [])
    assert (h.db.rows[KB], h.db.rows[QUEUE]) == (kb, queue)


def test_a_run_that_stopped_between_the_two_writes_is_finished(h):
    """佇列已有同內容的遷移列：不再新增一筆，文章清單更新到這一次讀到的，再刪 knowledge_base。"""
    half = {**PET_MOVED, "article_ids": [7]}
    out = _migrate(h, "--apply", kb=[PET], queue=[half])
    assert h.code == 0
    assert out[1] == PET_LINE + "｜佇列已有同內容的遷移列，接著做完"
    [row] = h.db.rows[QUEUE]
    assert row.pop("updated_at") is not None
    assert row == {k: v for k, v in PET_MOVED.items() if k != "updated_at"}
    assert h.db.rows[KB] == []
    assert _writes(h) == [(QUEUE, "update", "ペット"), (KB, "delete", "ペット")]


@pytest.mark.parametrize("change", [
    {"status": "rejected"}, {"origin": "auto_kb"}, {"suggested_tw": "召喚獸"}, {"en_term": "X"}, {"category": "X"}, {"notes": "X"},
])
def test_a_term_queued_with_other_content_is_left_alone_and_the_rest_still_moves(h, change):
    queued = {**PET_MOVED, **change}
    out = _migrate(h, "--apply", kb=[MOUNT, PET], queue=[queued])
    assert h.code == 1
    assert out[1] == PET_LINE + f"｜不搬：佇列已有這個詞，內容不同（{queued['status']}、{queued['origin']}）"
    assert out[-2:] == ["[kb_review] 搬完 1 列、不搬 1 列",
                        "[kb_review] 不搬的詞：先跑一次 auto-kb（它會把已收錄的詞移出佇列），再重跑 migrate"]
    assert (h.db.rows[KB], _terms(h, QUEUE)["ペット"]) == ([PET], queued)
    assert "マウント" in _terms(h, QUEUE)


def test_the_listing_counts_the_rows_it_will_not_move(h):
    out = _migrate(h, queue=[{**PET_MOVED, "status": "rejected"}])
    assert (h.code, _writes(h)) == (0, [])
    assert out[-2] == "[kb_review] 乾跑：要搬 1 列、不搬 1 列，沒有寫入；加 --apply 才搬"


@pytest.mark.parametrize("fault, step", [
    ({"fails": [(QUEUE, "insert", "ペット")]}, "寫佇列」：模擬失敗"),
    ({"ignored": [(QUEUE, "insert", "ペット")]}, "讀回佇列」：跟寫入的不一樣（None）"),
    ({"fails": [(KB, "delete", "ペット")]}, "刪 knowledge_base 那一列」：模擬失敗"),
    ({"ignored": [(KB, "delete", "ペット")]}, "讀回 knowledge_base」：那一列還在"),
])
def test_the_first_failure_stops_the_migration(h, fault, step):
    out = _migrate(h, "--apply", **fault)
    assert h.code == 1
    assert out[-2:] == ["[kb_review] 已搬完 0 列；停下的這一列之後還有 1 列沒有動", "[kb_review] 停在「ペット：" + step]
    assert PET in h.db.rows[KB]
    assert MOUNT in h.db.rows[KB]
    assert "マウント" not in _terms(h, QUEUE)


def test_a_row_made_manual_after_the_listing_is_not_deleted(h):
    out = _migrate(h, "--apply", kb=[PET], between={(KB, "delete", "ペット"): lambda rows: rows[KB][0].update(auto_generated=False)})
    assert (h.code, out[-1]) == (1, "[kb_review] 停在「ペット：讀回 knowledge_base」：那一列還在")
    assert h.db.rows[KB] == [{**PET, "auto_generated": False}]


def test_a_failure_on_a_later_row_keeps_the_rows_already_moved(h):
    out = _migrate(h, "--apply", fails=[(QUEUE, "insert", "マウント")])
    assert (h.code, out[-2]) == (1, "[kb_review] 已搬完 1 列；停下的這一列之後還有 0 列沒有動")
    assert (list(_terms(h, QUEUE)), MOUNT in h.db.rows[KB], PET in h.db.rows[KB]) == (["ペット"], True, False)


# ── 每一個呼叫都失敗一次 ───────────────────────────────────────

COMMANDS = {
    "list": (("list",), {"queue": [OMEGA]}),
    "confirm": (("confirm", "ペット", "--tw", "召喚獸"), {"queue": [MOVED]}),
    "reject": (("reject", "オメガ"), {"queue": [OMEGA]}),
    "migrate": (("migrate", "--since", SINCE, "--apply"), {"kb": [PET, MOUNT], "articles": ARTICLES}),
    "resume": (("migrate", "--since", SINCE, "--apply"), {"kb": [PET], "queue": [PET_MOVED], "articles": ARTICLES}),
}


@pytest.mark.parametrize("name", COMMANDS)
def test_any_call_that_raises_stops_the_command(h, name):
    argv, data = COMMANDS[name]
    h.run(*argv, **data)
    assert h.code == 0
    calls = list(h.db.calls)
    assert calls
    for i in range(len(calls)):
        out = h.run(*argv, **data, fails=[i])
        assert (h.code, h.db.calls) == (1, calls[:i + 1]), calls[i]
        assert out[-1].startswith("[kb_review] 停在「") and out[-1].endswith("」：模擬失敗")


@pytest.mark.parametrize("name", ["confirm", "reject", "migrate"])
def test_any_write_that_is_not_stored_stops_the_command(h, name):
    argv, data = COMMANDS[name]
    h.run(*argv, **data)
    calls = list(h.db.calls)
    writes = [i for i, c in enumerate(calls) if c[1] != "select"]
    assert writes
    for i in writes:
        h.run(*argv, **data, ignored=[i])
        assert (h.code, h.db.calls) == (1, calls[:i + 2]), calls[i]
