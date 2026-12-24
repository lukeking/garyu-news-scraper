"""auto-kb 的回答只進待確認佇列（spec 024 FR-007、FR-009、FR-010、FR-012）：跑真的 main()，只換資料庫的 client 與 Gemini。
假 DB 留著每張表的列：upsert 照欄位併進既有的列，讀取只回指名的欄、每次最多 1000 列，刪除回被刪的列；log 句子用字面值寫。"""
import copy
import datetime
import json
import logging
import os
import re
import sys
from types import SimpleNamespace

import pytest

_REPO = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, _REPO)
sys.path.insert(0, os.path.join(_REPO, "scripts"))

import auto_kb  # noqa: E402

KB = [{"jp_term": "ララ", "tw_term": "拉拉菲爾族"}]
OMEGA = {"jp_term": "オメガ", "tw_term": "歐米茄", "en_term": "Omega", "category": "副本", "notes": "一句說明",
         "deviation_reason": "玩家俗稱"}
NO_UNKNOWN = "沒有未知術語需要解析，跳過 Gemini；Step 5 的修補仍會執行"
DRY_GONE = "[不發布] 佇列：標記已消失的詞這次不判斷，只讀了這一次的輸出，不是全部文章"
ALL_HANDLED = "未知術語都已有建議或已駁回，這一次不送模型"
NO_ANSWER = "模型沒有回答任何詞，這一次沒有新建議"
KEYS = {"knowledge_base": "jp_term", "kb_review_queue": "jp_term", "articles": "id"}


class _Query:
    def __init__(self, db, table, op, payload=None, options=None):
        self.db, self.table, self.op, self.payload, self.options = db, table, op, payload, options or {}
        self.filters, self.order_col, self.window = {}, None, slice(0, 1000)

    def eq(self, col, val):
        self.filters[col] = val
        return self

    def order(self, col):
        self.order_col = col
        return self

    def range(self, start, end):
        self.window = slice(start, min(end + 1, start + 1000))
        return self

    def execute(self):
        return SimpleNamespace(data=self.db.run(self))


class _DB:
    def __init__(self, kb, queue, articles, fails):
        self.rows = {"knowledge_base": copy.deepcopy(kb), "kb_review_queue": copy.deepcopy(queue),
                     "articles": [{"content_type": "ffxiv", **a} for a in copy.deepcopy(articles)]}
        self.fails, self.calls = fails, []

    def table(self, name):
        return SimpleNamespace(
            select=lambda cols: _Query(self, name, "select", options={"cols": [c.strip() for c in cols.split(",")]}),
            insert=lambda row: _Query(self, name, "insert", row),
            upsert=lambda row, **options: _Query(self, name, "upsert", row, options),
            update=lambda patch: _Query(self, name, "update", patch),
            delete=lambda: _Query(self, name, "delete"),
        )

    def run(self, q):
        key = KEYS[q.table]
        target = q.payload[key] if q.op in ("insert", "upsert") else q.filters.get(key)
        self.calls.append((q.table, q.op, target))
        if (q.table, q.op, target) in self.fails:
            raise RuntimeError("模擬失敗")
        rows = self.rows[q.table]
        hit = [r for r in rows if all(r.get(c) == v for c, v in q.filters.items())]
        if q.op == "select":
            page = sorted(hit, key=lambda r: r[q.order_col])[q.window]
            return copy.deepcopy([{c: r.get(c) for c in q.options["cols"]} for r in page])
        if q.op == "delete":
            assert q.filters, "沒有篩選條件的刪除會清掉整張表"
            self.rows[q.table] = [r for r in rows if r not in hit]
            return copy.deepcopy(hit)
        elif q.op == "update":
            assert q.filters, "沒有篩選條件的更新會改到整張表"
            for r in hit:
                r.update(q.payload)
        else:
            old = [r for r in rows if r[key] == target]
            assert not old or q.options.get("on_conflict") == key
            if not old:
                rows.append(dict(q.payload))
            elif not q.options.get("ignore_duplicates"):
                old[0].update(q.payload)
        return []


@pytest.fixture
def h(monkeypatch, caplog):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "fake-not-a-real-key")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-not-a-real-key")
    monkeypatch.setenv("GITHUB_RUN_ID", "50717900367")
    monkeypatch.delenv("GARYU_RUN_MODE", raising=False)
    monkeypatch.delenv("ANALYSIS_OUTPUT_DIR", raising=False)
    h = SimpleNamespace(db=None, sent=[], msgs=[], exit="returned")

    def run(articles, answers=(), kb=KB, queue=(), fails=()):
        h.db, h.exit = _DB(kb, list(queue), articles, set(fails)), "returned"
        h.sent.clear()
        monkeypatch.setitem(sys.modules, "supabase", SimpleNamespace(create_client=lambda url, key: h.db))
        if answers is not None:
            monkeypatch.setattr(auto_kb, "call_gemini", lambda terms, *a, **k: h.sent.append(sorted(terms)) or (
                list(answers) if isinstance(answers, tuple) else answers))
        caplog.clear()
        with caplog.at_level(logging.INFO):
            try:
                auto_kb.main()
            except SystemExit as exc:
                h.exit = exc.code
        h.msgs = [r.getMessage() for r in caplog.records]
        return h.msgs

    h.run = run
    return h


def _article(aid, text):
    return {"id": aid, "analysis": {"summary": text}}


def _queued(term, status, **extra):
    return {"jp_term": term, "status": status, "origin": "auto_kb", "article_ids": [1], "updated_at": "舊", **extra}


def _queue(h):
    return {r["jp_term"]: r for r in h.db.rows["kb_review_queue"]}


def _summary(h, aid):
    return next(a for a in h.db.rows["articles"] if a["id"] == aid)["analysis"]["summary"]


def _writes(h):
    return [c for c in h.db.calls if c[1] != "select"]


# ── 回答只進佇列 ───────────────────────────────────────────────

def test_an_answer_becomes_a_suggestion_and_touches_neither_knowledge_base_nor_article(h):
    before = datetime.datetime.now(datetime.timezone.utc)
    h.run([_article(7, "打 [[オメガ]]"), _article(3, "[[オメガ]] 與 [[オメガ]]")], (OMEGA,))
    row = _queue(h)["オメガ"]
    assert before <= datetime.datetime.fromisoformat(row.pop("updated_at")) <= datetime.datetime.now(datetime.timezone.utc)
    assert row == {
        "jp_term": "オメガ", "status": "suggested", "suggested_tw": "歐米茄", "en_term": "Omega", "category": "副本",
        "notes": "一句說明", "deviation_reason": "玩家俗稱", "origin": "auto_kb", "article_ids": [3, 7],
        "suggested_run": "50717900367"}
    assert h.db.rows["knowledge_base"] == KB
    assert _writes(h) == [("kb_review_queue", "upsert", "オメガ")], "只寫佇列，而且一次"
    assert (_summary(h, 7), _summary(h, 3)) == ("打 [[オメガ]]", "[[オメガ]] 與 [[オメガ]]")


def test_optional_fields_and_run_id_are_empty_when_absent(h, monkeypatch):
    monkeypatch.delenv("GITHUB_RUN_ID")
    h.run([_article(1, "[[オメガ]]")], ({"jp_term": " オメガ ", "tw_term": " 歐米茄 ", "en_term": None},))
    row = _queue(h)["オメガ"]
    assert row["suggested_tw"] == "歐米茄"
    assert [row[c] for c in ("en_term", "category", "notes", "deviation_reason", "suggested_run")] == [""] * 5


def test_patching_uses_the_knowledge_base_and_not_this_runs_answer(h):
    msgs = h.run([_article(1, "[[ララ]] 打 [[オメガ]]"), _article(2, "[[オメガ]]"), _article(3, "[[spiky boy]]")], (OMEGA,))
    assert [_summary(h, i) for i in (1, 2, 3)] == ["拉拉菲爾族 打 [[オメガ]]", "[[オメガ]]", "spiky boy"]
    assert "修補：2 篇（只用術語庫已有的詞）" in msgs


def test_an_article_that_cannot_be_updated_is_not_counted_as_patched(h):
    msgs = h.run([_article(1, "[[ララ]]"), _article(2, "[[ララ]]")], fails=[("articles", "update", 1)])
    assert "修補：1 篇（只用術語庫已有的詞）" in msgs


# ── 哪些詞送模型 ───────────────────────────────────────────────

def test_only_terms_without_a_decision_are_sent(h):
    queue = [_queued("待確認詞", "suggested", suggested_tw="甲"), _queued("駁回詞一", "rejected"),
             _queued("駁回詞二", "rejected"), _queued("未解詞", "unresolved")]
    msgs = h.run([_article(4, "[[待確認詞]] [[駁回詞一]] [[駁回詞二]] [[未解詞]] [[新詞]]")], (OMEGA,), queue=queue)
    assert h.sent == [["新詞", "未解詞"]]
    assert "發現未知術語 5 個：待確認詞, 新詞, 未解詞, 駁回詞一, 駁回詞二" in msgs
    assert "略過送模型：已有建議 1 個、已駁回 2 個" in msgs
    assert "送模型 2 個；模型回答 1 個" in msgs


def test_a_suggested_or_rejected_row_only_gets_new_article_ids(h):
    suggested = _queued("待確認詞", "suggested", suggested_tw="甲", notes="原本的說明", suggested_run="1")
    rejected = _queued("駁回詞", "rejected")
    h.run([_article(9, "[[待確認詞]]"), _article(4, "[[待確認詞]] [[駁回詞]]")], queue=[suggested, rejected])
    rows = _queue(h)
    assert [rows[t].pop("updated_at") != "舊" for t in ("待確認詞", "駁回詞")] == [True, True]
    del suggested["updated_at"], rejected["updated_at"]
    assert rows == {"待確認詞": {**suggested, "article_ids": [4, 9]}, "駁回詞": {**rejected, "article_ids": [4]}}


def test_all_unknown_terms_already_handled_says_so_and_still_patches(h):
    msgs = h.run([_article(1, "[[待確認詞]] 與 [[ララ]]")], queue=[_queued("待確認詞", "suggested")])
    assert h.sent == []
    assert ALL_HANDLED in msgs and NO_UNKNOWN not in msgs and NO_ANSWER not in msgs
    assert "送模型 0 個；模型回答 0 個" in msgs
    assert _summary(h, 1) == "[[待確認詞]] 與 拉拉菲爾族"


def test_an_unresolved_row_is_promoted_when_the_model_answers(h):
    h.run([_article(6, "[[オメガ]]")], (OMEGA,), queue=[_queued("オメガ", "unresolved", created_at="第一次")])
    row = _queue(h)["オメガ"]
    assert (row["status"], row["suggested_tw"], row["article_ids"], row["created_at"]) == ("suggested", "歐米茄", [6], "第一次")


def test_rerunning_does_not_ask_again_or_replace_the_suggestion(h):
    articles = [_article(1, "[[オメガ]]")]
    h.run(articles, (OMEGA,))
    first = h.db.rows["kb_review_queue"]
    h.run(articles, ({**OMEGA, "tw_term": "另一個譯名"},), queue=first)
    assert h.sent == []
    assert [r["suggested_tw"] for r in h.db.rows["kb_review_queue"]] == ["歐米茄"]


def test_a_queue_longer_than_one_page_is_read_to_the_end(h):
    terms = [f"詞{i:04d}" for i in range(1001)]
    h.run([_article(1, " ".join(f"[[{t}]]" for t in terms))], queue=[_queued(t, "rejected") for t in terms])
    assert h.sent == []


# ── 模型回答裡不收的項目，各有原因 ──────────────────────────────

@pytest.mark.parametrize("entry, reason", [
    ("オメガ", "[KB AUTO-MISS] 格式不合，不是物件：オメガ"),
    ({"tw_term": "歐米茄"}, "[KB AUTO-MISS] 格式不合，缺 jp_term：{'tw_term': '歐米茄'}"),
    ({"jp_term": " ", "tw_term": "歐米茄"}, "[KB AUTO-MISS] 格式不合，缺 jp_term：{'jp_term': ' ', 'tw_term': '歐米茄'}"),
    ({"jp_term": "オメガ", "tw_term": ""}, "[KB AUTO-MISS] 格式不合，缺 tw_term：{'jp_term': 'オメガ', 'tw_term': ''}"),
    ({"jp_term": "オメガ", "tw_term": 5}, "[KB AUTO-MISS] 格式不合，tw_term 不是字串：{'jp_term': 'オメガ', 'tw_term': 5}"),
    ({"jp_term": "オメガ", "tw_term": "歐米茄", "deviation_reason": ["甲"]},
     "[KB AUTO-MISS] 格式不合，deviation_reason 不是字串：{'jp_term': 'オメガ', 'tw_term': '歐米茄', 'deviation_reason': ['甲']}"),
])
def test_an_item_with_a_bad_shape_is_skipped_with_its_reason_and_the_rest_are_kept(h, entry, reason):
    msgs = h.run([_article(1, "[[オメガ]] [[後一個詞]]")], (entry, {"jp_term": "後一個詞", "tw_term": "後譯"}))
    assert msgs.count(reason) == 1
    assert "送模型 2 個；模型回答 2 個" in msgs
    assert "待確認：新建建議 1 個；格式不合略過 1 個（逐項印原因）" in msgs
    assert {t: r["status"] for t, r in _queue(h).items()} == {"オメガ": "unresolved", "後一個詞": "suggested"}


def test_answers_that_were_already_decided_are_not_stored_again(h):
    queue = [_queued("待確認詞", "suggested", suggested_tw="甲"), _queued("駁回詞", "rejected")]
    msgs = h.run([_article(1, "[[オメガ]]")], (
        OMEGA, {**OMEGA, "tw_term": "第二個譯名"}, {"jp_term": "ララ", "tw_term": "別的"},
        {"jp_term": "拉拉菲爾族", "tw_term": "別的"},
        {"jp_term": "待確認詞", "tw_term": "別的"}, {"jp_term": "駁回詞", "tw_term": "別的"}), queue=queue)
    assert [m for m in msgs if m.startswith("術語 ")] == [
        "術語 オメガ 已有建議，不覆寫", "術語 ララ 已存在，跳過", "術語 拉拉菲爾族 已存在，跳過",
        "術語 待確認詞 已有建議，不覆寫", "術語 駁回詞 已駁回，不覆寫"]
    assert "待確認：新建建議 1 個；格式不合略過 0 個（逐項印原因）" in msgs
    rows = _queue(h)
    assert rows.pop("オメガ")["suggested_tw"] == "歐米茄"
    assert list(rows.values()) == queue
    assert h.db.rows["knowledge_base"] == KB


def test_an_answer_for_a_term_that_was_not_sent_is_kept_and_named(h):
    msgs = h.run([_article(1, "[[新詞]]")], (OMEGA,))
    assert "術語 オメガ 不在這次送出的詞裡，仍存成建議" in msgs
    assert (_queue(h)["オメガ"]["status"], _queue(h)["オメガ"]["article_ids"]) == ("suggested", [])


def test_no_answer_says_so_and_records_the_terms_as_unresolved(h):
    msgs = h.run([_article(2, "[[新詞]]")])
    assert NO_ANSWER in msgs and ALL_HANDLED not in msgs and NO_UNKNOWN not in msgs
    assert "送模型 1 個；模型回答 0 個" in msgs
    row = _queue(h)["新詞"]
    assert row.pop("updated_at")
    assert row == {"jp_term": "新詞", "status": "unresolved", "origin": "auto_kb", "article_ids": [2]}


@pytest.mark.parametrize("answers, kind", [({"terms": [OMEGA]}, "dict"), (None, "NoneType")])
def test_an_answer_that_is_not_a_list_says_so_and_suggests_nothing(h, monkeypatch, answers, kind):
    monkeypatch.setattr(auto_kb, "call_gemini", lambda *a, **k: answers)
    msgs = h.run([_article(1, "[[オメガ]] [[ララ]]")], None)
    assert f"模型的回答不是清單（{kind}），這一次沒有新建議" in msgs
    assert NO_ANSWER not in msgs
    assert _queue(h)["オメガ"]["status"] == "unresolved"
    assert _summary(h, 1) == "[[オメガ]] 拉拉菲爾族"


def test_a_truncated_answer_suggests_nothing(h, monkeypatch):
    text = json.dumps([OMEGA], ensure_ascii=False)[:-5]
    reply = SimpleNamespace(status_code=200, raise_for_status=lambda: None,
                            json=lambda: {"candidates": [{"content": {"parts": [{"text": text}]}}]})
    monkeypatch.setitem(sys.modules, "requests", SimpleNamespace(post=lambda *a, **k: reply))
    monkeypatch.setattr(auto_kb.time, "sleep", lambda _s: None)
    msgs = h.run([_article(1, "[[オメガ]]")], None)
    assert "Gemini 所有重試均失敗，跳過本次 KB 擴充" in msgs and NO_ANSWER in msgs
    assert _queue(h)["オメガ"]["status"] == "unresolved"


# ── 未解的詞與清理 ─────────────────────────────────────────────

def test_unresolved_terms_are_recorded_and_terms_now_in_the_knowledge_base_removed(h):
    queue = [_queued("ララ", "suggested"), _queued("拉拉菲爾族", "rejected"), _queued("舊詞", "unresolved")]
    msgs = h.run([_article(5, "[[舊詞]] [[新詞]] [[ララ]] [[地下城]]"), _article(2, "[[新詞]]")], queue=queue)
    rows = _queue(h)
    assert {t: (r["status"], r["article_ids"]) for t, r in rows.items()} == {
        "舊詞": ("unresolved", [5]), "新詞": ("unresolved", [2, 5])}, "正規化表換掉的詞不算未解"
    assert "佇列：未解 2 個（新增 1 個）；移除已收錄 2 個；移除標記已消失 0 個" in msgs


def test_a_migrated_row_keeps_the_articles_that_hold_its_old_translation(h):
    row = _queued("搬來的詞", "suggested", suggested_tw="甲", origin="migrated", article_ids=[10, 11])
    h.run([_article(4, "[[搬來的詞]]")], queue=[row])
    after = _queue(h)["搬來的詞"]
    assert after.pop("updated_at") != row.pop("updated_at")
    assert after == row


def test_a_migrated_row_is_removed_only_when_its_own_term_is_in_the_knowledge_base(h):
    kb = KB + [{"jp_term": "フリーカンパニー", "tw_term": "FC"}, {"jp_term": "收錄了", "tw_term": "乙"}]
    queue = [_queued("FC", "suggested", origin="migrated", article_ids=[10, 11]),
             _queued("收錄了", "suggested", origin="migrated"), _queued("拉拉菲爾族", "suggested")]
    msgs = h.run([_article(1, "沒有標記")], kb=kb, queue=queue)
    assert {t: r["article_ids"] for t, r in _queue(h).items()} == {"FC": [10, 11]}, "只跟別列的譯名同字，文章清單要留著"
    assert _gone_line(0, 2, 0) in msgs


def test_a_row_created_by_another_run_in_between_is_not_overwritten(h, monkeypatch):
    late = _queued("新詞", "suggested", suggested_tw="甲")

    def answer(*_a, **_k):
        h.db.rows["kb_review_queue"].append(dict(late))
        return []

    monkeypatch.setattr(auto_kb, "call_gemini", answer)
    h.run([_article(4, "[[新詞]]")], None)
    assert h.db.rows["kb_review_queue"] == [late]


def test_a_failed_queue_write_is_named_not_counted_and_the_rest_go_on(h):
    fails = [("kb_review_queue", "upsert", "オメガ"), ("kb_review_queue", "update", "舊詞"), ("kb_review_queue", "delete", "ララ")]
    msgs = h.run([_article(1, "[[オメガ]] [[後一個詞]] [[舊詞]] [[新詞]]")],
                 (OMEGA, {"jp_term": "後一個詞", "tw_term": "後譯"}),
                 queue=[_queued("ララ", "suggested"), _queued("拉拉菲爾族", "rejected"), _queued("舊詞", "unresolved")], fails=fails)
    assert "無法寫入建議 オメガ：模擬失敗" in msgs
    assert "無法把未解的詞 オメガ 寫進佇列（新增）：模擬失敗" in msgs
    assert "無法把未解的詞 舊詞 寫進佇列（更新）：模擬失敗" in msgs
    assert "無法從佇列移除 ララ（已收錄）：模擬失敗" in msgs
    assert "待確認：新建建議 1 個；格式不合略過 0 個（逐項印原因）" in msgs
    assert "佇列：未解 4 個（新增 1 個）；移除已收錄 1 個；移除標記已消失 0 個" in msgs
    assert set(_queue(h)) == {"ララ", "舊詞", "後一個詞", "新詞"}


# ── 標記已從所有文章消失的未解詞 ───────────────────────────────

def _gone_line(open_terms, in_kb, gone):
    return f"佇列：未解 {open_terms} 個（新增 0 個）；移除已收錄 {in_kb} 個；移除標記已消失 {gone} 個"


def test_an_unresolved_row_whose_marker_is_gone_everywhere_is_removed_and_counted(h):
    msgs = h.run([_article(1, "沒有標記")], queue=[_queued("消失的詞", "unresolved"), _queued("也消失的詞", "unresolved")])
    assert _queue(h) == {}
    assert _gone_line(0, 0, 2) in msgs
    assert DRY_GONE not in msgs


def test_an_unresolved_row_is_kept_while_one_article_still_has_the_marker(h):
    msgs = h.run([_article(1, "沒有標記"), _article(2, "[[還在的詞]]")], queue=[_queued("還在的詞", "unresolved")])
    assert _queue(h)["還在的詞"]["article_ids"] == [2]
    assert _gone_line(1, 0, 0) in msgs


@pytest.mark.parametrize("status, origin", [
    ("suggested", "auto_kb"), ("rejected", "auto_kb"), ("suggested", "migrated"), ("unresolved", "migrated"),
])
def test_other_rows_are_kept_untouched_when_the_marker_is_gone(h, status, origin):
    row = _queued("消失的詞", status, origin=origin)
    msgs = h.run([_article(1, "沒有標記")], queue=[row])
    assert h.db.rows["kb_review_queue"] == [row]
    assert _gone_line(0, 0, 0) in msgs


def test_a_marker_that_patching_takes_out_of_the_last_article_counts_as_gone(h):
    msgs = h.run([_article(1, "[[spiky boy]]")], queue=[_queued("spiky boy", "unresolved")])
    assert _queue(h) == {}
    assert _gone_line(0, 0, 1) in msgs


def test_a_removed_term_that_is_in_the_knowledge_base_is_counted_once(h):
    msgs = h.run([_article(1, "沒有標記")], queue=[_queued("ララ", "unresolved"), _queued("消失的詞", "unresolved")])
    assert _queue(h) == {}
    assert _gone_line(0, 1, 1) in msgs
    assert _writes(h).count(("kb_review_queue", "delete", "ララ")) == 1


def test_a_failed_removal_of_a_gone_term_is_named_not_counted_and_the_rest_go_on(h):
    msgs = h.run([_article(1, "沒有標記")], queue=[_queued("消失一", "unresolved"), _queued("消失二", "unresolved")],
                 fails=[("kb_review_queue", "delete", "消失一")])
    assert "無法從佇列移除 消失一（標記已消失）：模擬失敗" in msgs
    assert list(_queue(h)) == ["消失一"]
    assert _gone_line(0, 0, 1) in msgs


def test_a_row_that_got_a_suggestion_after_it_was_read_is_not_removed(h, monkeypatch):
    def answer(*_a, **_k):
        h.db.rows["kb_review_queue"][0].update(status="suggested", suggested_tw="甲")
        return []

    monkeypatch.setattr(auto_kb, "call_gemini", answer)
    msgs = h.run([_article(1, "[[新詞]]")], None, queue=[_queued("消失的詞", "unresolved")])
    assert _queue(h)["消失的詞"]["suggested_tw"] == "甲"
    assert "沒有從佇列移除 消失的詞（標記已消失）：沒有符合的列，讀佇列之後被改過或已不在" in msgs
    assert "佇列：未解 1 個（新增 1 個）；移除已收錄 0 個；移除標記已消失 0 個" in msgs


# ── 讀不到就停；每一次 run 都印計數 ─────────────────────────────

@pytest.mark.parametrize("table", ["knowledge_base", "kb_review_queue"])
def test_an_unreadable_table_ends_the_run_before_the_model_and_the_articles(h, table):
    msgs = h.run([_article(1, "[[ララ]] [[新詞]]")], (OMEGA,), fails=[(table, "select", None)])
    assert msgs[-1] == f"無法讀取 {table} 表格：模擬失敗"
    assert (h.exit, h.sent, _writes(h)) == (0, [], [])
    assert _summary(h, 1) == "[[ララ]] [[新詞]]"


def test_a_run_without_unknown_terms_prints_its_reason_and_every_count(h):
    msgs = h.run([_article(1, "[[ララ]]")])
    lines = ["讀到 FFXIV 文章 1 篇，其中帶標記 1 篇", "發現未知術語 0 個：（無）", NO_UNKNOWN, "略過送模型：已有建議 0 個、已駁回 0 個", "送模型 0 個；模型回答 0 個",
             "待確認：新建建議 0 個；格式不合略過 0 個（逐項印原因）", "佇列：未解 0 個（新增 0 個）；移除已收錄 0 個；移除標記已消失 0 個",
             "修補：1 篇（只用術語庫已有的詞）"]
    assert [m for m in msgs if m in lines] == lines
    assert ALL_HANDLED not in msgs and NO_ANSWER not in msgs


@pytest.mark.parametrize("articles, line", [
    ([], "讀到 FFXIV 文章 0 篇，其中帶標記 0 篇"),
    ([{"id": 1, "analysis": {"summary": "沒有標記"}}], "讀到 FFXIV 文章 1 篇，其中帶標記 0 篇"),
])
def test_the_log_tells_an_empty_read_from_articles_without_markers(h, articles, line):
    msgs = h.run(articles, queue=[_queued("消失的詞", "unresolved")])
    assert line in msgs
    assert _gone_line(0, 0, 1) in msgs


# ── 不發布的第二級 ─────────────────────────────────────────────

def test_dry_full_reads_the_queue_and_prints_what_it_would_write(h, monkeypatch, tmp_path):
    monkeypatch.setenv("GARYU_RUN_MODE", "dry-full")
    monkeypatch.setenv("ANALYSIS_OUTPUT_DIR", str(tmp_path))
    text = "[[オメガ]] [[待確認詞]] [[新詞]] [[ララ]]"
    (tmp_path / "ffxiv_articles.json").write_text(json.dumps({"articles": [{"analysis": {"summary": text}}]}), encoding="utf-8")
    queue = [_queued("待確認詞", "suggested"), _queued("ララ", "rejected"), _queued("這次沒出現的詞", "unresolved")]
    msgs = h.run([_article(1, "[[資料庫裡的詞]]")], (OMEGA, OMEGA, "壞項目"), queue=queue)
    assert h.sent == [["オメガ", "新詞"]]
    assert _writes(h) == []
    assert "[不發布] 待確認：會新建建議 1 個；格式不合略過 1 個（逐項印原因）" in msgs
    assert "[不發布] 佇列：會寫入未解 3 個（新增 1 個）；會移除已收錄 1 個，沒有寫入" in msgs
    assert msgs.count(DRY_GONE) == 1
    assert not [m for m in msgs if m.startswith(("待確認：", "佇列：", "修補："))], "沒有寫入時不印寫入的句子"
    data = json.loads((tmp_path / "auto_kb_entries.json").read_text(encoding="utf-8"))
    assert data["entries"] == [{"jp_term": "オメガ", "tw_term": "歐米茄", "en_term": "Omega", "category": "副本",
                                "notes": "一句說明", "auto_generated": True}], "偏離理由不進這個檔"


# ── migration 007 與程式的值一致 ───────────────────────────────

def _migration():
    with open(os.path.join(_REPO, "supabase_migrations", "007_kb_review_queue.sql"), encoding="utf-8") as f:
        return f.read()


@pytest.mark.parametrize("column, constant", [("status", "QUEUE_STATUSES"), ("origin", "QUEUE_ORIGINS")])
def test_queue_values_match_the_check_constraint(column, constant):
    [listed] = re.findall(rf"CHECK \({column} IN \(([^)]*)\)\)", _migration())
    assert sorted(getattr(auto_kb, constant)) == sorted(re.findall(r"'([^']+)'", listed))


def test_migration_grants_only_service_role_and_enables_row_level_security():
    """本機的 setup_test_db.sh 會補授權，整合測試看不到漏寫的 GRANT。"""
    sql = _migration()
    assert re.findall(r"^GRANT .*$", sql, re.M) == [
        "GRANT SELECT, INSERT, UPDATE, DELETE ON public.kb_review_queue TO service_role;"]
    assert re.findall(r"^REVOKE .*$", sql, re.M) == [
        "REVOKE ALL ON public.kb_review_queue FROM anon, authenticated;"], "預設權限會授權給這兩個角色，要明寫撤掉"
    assert "ALTER TABLE public.kb_review_queue ENABLE ROW LEVEL SECURITY;" in sql
    assert "CREATE POLICY" not in sql
    assert sql.rstrip().endswith("NOTIFY pgrst, 'reload schema';")
    made = sql.index("CREATE TABLE IF NOT EXISTS kb_review_queue")
    for later in ("GRANT", "REVOKE", "ALTER TABLE"):
        assert made < re.search(rf"^{later} ", sql, re.M).start(), f"{later} 排在建表之前：新庫上那張表還不存在"
