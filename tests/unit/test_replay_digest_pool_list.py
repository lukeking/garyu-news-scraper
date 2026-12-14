"""`replay_digest_pool.py --list`（spec 022 T001）：把重播的池逐篇列成 JSON Lines，給基準判讀用。
邊界只換 gh、資料庫與設定；假庫真的投影 select 的欄位、真的套 .eq／.in_，選材與判斷用真的。
"""
import json
import os
import re
import sys
import types

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))

import replay_digest_pool as rp  # noqa: E402
from src.report_review import BOILERPLATE  # noqa: E402

CATEGORY = "道安政策"
SIBLING = "交通法規"
TOPIC = f"{CATEGORY} · 彙整"
CFG = {"quality_floor": 0.2, "max_articles": 15,
       "include_categories": [SIBLING], "trigger_count": 10}
WEEK, PREV_WEEK, RUN = "2026-12-07", "2026-11-30", "49000000001"
LONG = "交通部公告新制，自下月起機車考照規則調整，詳列申請流程與注意事項供民眾參考。"
GONE = "https://gone.test/7"
MOTO = "https://moto.test/9"
KEYS = {"week", "run", "title", "link", "source", "major_category",
        "initial_quality_score", "summary_len", "title_only", "selected"}
_START_FMT = "正在彙整：%s（選材 %d 篇／池 %d 篇）"
_COMPOSITION_FMT = "digest[%s] 池組成：%s = %d"
REBUILT = f"{CATEGORY} 2 ＋ {SIBLING} 3"


def _row(n, category, title, summary, score):
    return {"link": f"https://a.test/{n}", "title": title, "source": f"來源{n}",
            "major_category": category, "initial_quality_score": score, "summary": summary}


# 表的順序故意不照連結排；/4 分數高卻沒被發布，/5 的摘要只有樣板字
ARTICLES = [
    _row(3, SIBLING, "三", None, 0.1),
    _row(1, CATEGORY, "道安新聞一", "道安新聞一", 0.9),
    _row(5, SIBLING, "五", BOILERPLATE[0], 0.6),
    _row(2, CATEGORY, "道安新聞二", LONG, 0.7),
    _row(4, SIBLING, "四", LONG, 0.8),
    {"link": MOTO, "title": "機車", "source": "x", "major_category": "機車事故",
     "initial_quality_score": 0.5, "summary": LONG},
]
# 兩列誘餌排在真的前面：同週別的標籤、別週同標籤；少一個 .eq 就會讀到它們
DECOYS = [
    {"week_start_date": WEEK, "topic_label": f"{CATEGORY} · 交通安全",
     "source_article_links": ["https://a.test/3", "https://a.test/4", "https://a.test/5"]},
    {"week_start_date": PREV_WEEK, "topic_label": TOPIC,
     "source_article_links": ["https://a.test/4", "https://a.test/5"]},
]
REAL = {"week_start_date": WEEK, "topic_label": TOPIC,
        "source_article_links": ["https://a.test/1", {"link": "https://a.test/2", "title": "二"}, GONE]}


class _Query:
    def __init__(self, rows):
        self.rows, self.cols, self.eqs, self.batch = rows, None, {}, None

    def select(self, cols):
        self.cols = cols.split(",")
        return self

    def eq(self, key, value):
        self.eqs[key] = value
        return self

    def in_(self, key, values):
        self.batch = (key, set(values))
        return self

    def execute(self):
        rows = [r for r in self.rows if all(r.get(k) == v for k, v in self.eqs.items())]
        if self.batch:
            rows = [r for r in rows if r[self.batch[0]] in self.batch[1]]
        return types.SimpleNamespace(data=[{c: r.get(c) for c in self.cols} for r in rows])


class _FakeDB:
    def __init__(self, articles=None, reports=None):
        self.tables = {"articles": ARTICLES if articles is None else articles,
                       "hot_topic_reports": DECOYS + [REAL] if reports is None else reports}
        self.touched = []

    def table(self, name):
        self.touched.append(name)
        return _Query(self.tables[name])


def _patch_line(*links):
    inner = "%2C".join(f"%22{l}%22" for l in links)
    return f'time=x PATCH https://x.supabase.co/rest/v1/articles?link=in.%28{inner}%29 "HTTP/2 204"'


def _log(n=2, m=5, start=None, composition=None):
    """選材前的池組成行（給了才有）、digest 的起點錨（帶選材 n、池 m）、標池的 PATCH、終點錨。"""
    links = [a["link"] for a in ARTICLES]
    head = [f"x INFO {_COMPOSITION_FMT % (CATEGORY, composition, 5)}"] if composition else []
    return "\n".join(head + [
        "x INFO " + (start or _START_FMT % (TOPIC, n, m)),
        _patch_line(*links[:3]), _patch_line(*links[3:]),
        f"x INFO digest[{CATEGORY}] consumed={m}",
    ])


def _fake_gh(monkeypatch, stdout):
    monkeypatch.setattr(
        rp.subprocess, "run",
        lambda *a, **k: types.SimpleNamespace(stdout=stdout, returncode=0),
    )


def _run(monkeypatch, capsys, argv, log=None, db=None):
    import src.pipeline_config as pc
    import src.storage as st

    db = db or _FakeDB()
    _fake_gh(monkeypatch, log or _log())
    monkeypatch.setattr(st, "_get_client", lambda: db)
    monkeypatch.setattr(pc, "load_pipeline_config", lambda: {"category_digest": {CATEGORY: CFG}})
    monkeypatch.setattr(sys, "argv", ["replay_digest_pool.py", RUN, *argv])
    rp.main()
    return capsys.readouterr()


def _list(monkeypatch, capsys, **kw):
    out, err = _run(monkeypatch, capsys, ["--list", "--week", WEEK], **kw)
    return [json.loads(l) for l in out.splitlines()], out, err


def _by_link(records):
    return {r["link"]: r for r in records}


def test_stdout_is_pure_jsonl_with_exactly_the_documented_keys(monkeypatch, capsys):
    records, out, err = _list(monkeypatch, capsys)
    assert out.endswith("\n") and len(records) == 5, "池裡 5 篇；機車事故那篇不屬於這個池"
    for r in records:
        assert set(r) == KEYS
        assert (r["week"], r["run"]) == (WEEK, RUN) and isinstance(r["run"], str)
        assert type(r["title_only"]) is bool and type(r["selected"]) is bool
        assert type(r["summary_len"]) is int
    for human in ("套用設定", "從 log 還原", "DB 取回", "重建池組成"):
        assert human not in out and human in err, f"{human} 這行要在 stderr，不能混進 stdout"


def test_row_values_come_straight_from_the_database_row(monkeypatch, capsys):
    records, _, _ = _list(monkeypatch, capsys)
    got = _by_link(records)["https://a.test/2"]
    assert (got["title"], got["source"], got["major_category"], got["initial_quality_score"]) == \
        ("道安新聞二", "來源2", CATEGORY, 0.7)


def test_records_come_out_sorted_by_link_whatever_order_the_db_returns(monkeypatch, capsys):
    records, _, _ = _list(monkeypatch, capsys)
    assert [r["link"] for r in records] == [f"https://a.test/{i}" for i in range(1, 6)]


def test_selected_follows_the_published_links_not_a_recomputed_selection(monkeypatch, capsys):
    """/4 分數 0.8、過底線，重算選材會選它；報告沒引用它就是沒選。字串與 dict 兩種寫法都要認。"""
    records, _, _ = _list(monkeypatch, capsys)
    assert {r["link"][-1]: r["selected"] for r in records} == {
        "1": True, "2": True, "3": False, "4": False, "5": False}


def test_summary_len_and_title_only(monkeypatch, capsys):
    """摘要與標題相同、摘要空、摘要只有樣板字都算只有標題；樣板字的 summary_len 仍是它的長度。"""
    got = _by_link(_list(monkeypatch, capsys)[0])
    seen = {n: (got[f"https://a.test/{n}"]["summary_len"], got[f"https://a.test/{n}"]["title_only"])
            for n in range(1, 6)}
    assert seen == {1: (5, True), 2: (len(LONG), False), 3: (0, True),
                    4: (len(LONG), False), 5: (len(BOILERPLATE[0]), True)}


def test_title_only_is_delegated_to_the_analyzer_function(monkeypatch, capsys):
    """換掉 analyzer 那個函式，旗標就跟著變——證明沒有另寫一份判斷。"""
    import src.analyzer as an
    monkeypatch.setattr(an, "_is_title_only_article", lambda a: a["link"].endswith("/4"))
    got = _by_link(_list(monkeypatch, capsys)[0])
    assert {n: got[f"https://a.test/{n}"]["title_only"] for n in range(1, 6)} == {
        1: False, 2: False, 3: False, 4: True, 5: False}


def test_rows_for_now_selects_the_summary_column(monkeypatch):
    import src.storage as st
    monkeypatch.setattr(st, "_get_client", lambda: _FakeDB())
    got = rp.rows_for(["https://a.test/2"], [CATEGORY])
    assert got[0]["summary"] == LONG and got[0]["initial_quality_score"] == 0.7


@pytest.mark.parametrize("n,m,pool_word,selected_word", [
    (2, 5, "相同", "相同"), (2, 6, "不同", "相同"), (3, 5, "相同", "不同"), (3, 6, "不同", "不同"),
])
def test_self_checks_compare_pool_and_selected_counts_separately(
        monkeypatch, capsys, n, m, pool_word, selected_word):
    """重建出來是池 5、選進 2；log 說 n、m。不一致只報告，不中止，stdout 照樣完整。"""
    records, _, err = _list(monkeypatch, capsys, log=_log(n, m))
    lines = {l.split("：")[0]: l for l in err.splitlines()}
    assert lines["池篇數"] == f"池篇數：重建 5／log 起點錨 {m} → {pool_word}"
    assert lines["選進篇數"] == f"選進篇數：重建 2／log 起點錨 {n} → {selected_word}"
    assert len(records) == 5


def test_selected_count_is_over_pool_rows_and_published_extras_are_reported(monkeypatch, capsys):
    """報告引用 3 篇，其中 GONE 不在池裡；選進數照池裡對得上的算（2），不是引用的總數（3）。"""
    _, _, err = _list(monkeypatch, capsys)
    assert "報告引用 3 篇，池內對得上 2 篇" in err
    assert "選進篇數：重建 2／log 起點錨 2 → 相同" in err


def test_composition_line_is_printed_to_stderr(monkeypatch, capsys):
    _, out, err = _list(monkeypatch, capsys)
    assert f"重建池組成：{CATEGORY} 2 ＋ {SIBLING} 3 = 5" in err.splitlines()


@pytest.mark.parametrize("reports", [
    [], DECOYS, [{**REAL, "week_start_date": PREV_WEEK}], [{**REAL, "topic_label": f"{CATEGORY} · 交通安全"}],
])
def test_missing_published_row_exits_naming_week_and_topic(monkeypatch, capsys, reports):
    """沒有這週這個標籤的已發布列：不能靜靜地全標成沒選進。"""
    with pytest.raises(SystemExit) as e:
        _run(monkeypatch, capsys, ["--list", "--week", WEEK], db=_FakeDB(reports=reports))
    assert isinstance(e.value.code, str) and WEEK in e.value.code and TOPIC in e.value.code
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("links", [[], None])
def test_published_row_without_links_exits_instead_of_flagging_nothing(monkeypatch, capsys, links):
    row = {**REAL, "source_article_links": links}
    with pytest.raises(SystemExit) as e:
        _run(monkeypatch, capsys, ["--list", "--week", WEEK], db=_FakeDB(reports=[row]))
    assert isinstance(e.value.code, str) and WEEK in e.value.code
    assert capsys.readouterr().out == ""


def test_empty_pool_exits_instead_of_printing_nothing(monkeypatch, capsys):
    with pytest.raises(SystemExit) as e:
        _run(monkeypatch, capsys, ["--list", "--week", WEEK], db=_FakeDB(articles=[]))
    assert isinstance(e.value.code, str) and "取回 0 篇" in e.value.code
    assert capsys.readouterr().out == ""


def test_start_anchor_without_counts_exits_in_list_mode_but_not_in_default_mode(monkeypatch, capsys):
    """起點錨讀不出選材／池篇數，自檢就空了；--list 要拒跑，原本只要連結的路徑照舊。"""
    log = _log(start=f"正在彙整：{TOPIC}（格式變了）")
    with pytest.raises(SystemExit) as e:
        _run(monkeypatch, capsys, ["--list", "--week", WEEK], log=log)
    assert isinstance(e.value.code, str) and "選材" in e.value.code
    assert capsys.readouterr().out == ""
    _fake_gh(monkeypatch, log)
    assert len(rp.links_from_log(RUN, "o/r", CATEGORY)) == 6


def test_digest_window_reads_counts_from_the_producers_real_log_format(monkeypatch):
    """起點錨的格式從產出端那一行原文取出來代入；產出端改了字，這裡先紅。"""
    src = open(os.path.join(os.path.dirname(__file__), "..", "..", "scripts",
                            "traffic_weekly_analysis.py"), encoding="utf-8").read()
    fmt = re.search(r'"(正在彙整：%s（[^"]*）)"', src).group(1)
    assert fmt == _START_FMT
    _fake_gh(monkeypatch, _log(start=fmt % (TOPIC, 25, 36)))
    links, n_selected, n_pool, logged = rp.digest_window(RUN, "o/r", CATEGORY)
    assert (n_selected, n_pool, len(links), logged) == (25, 36, 6, None)


def test_counts_come_from_this_categorys_anchor_not_an_earlier_one(monkeypatch):
    """同一次 run 的前一個類別也印一行起點錨；讀整份 log 的第一個就會拿到它的數字。"""
    moto = "\n".join([
        "x INFO " + _START_FMT % ("機車事故 · 彙整", 7, 9),
        _patch_line("https://moto.test/1"), "x INFO digest[機車事故] consumed=9",
    ])
    _fake_gh(monkeypatch, moto + "\n" + _log())
    links, n_selected, n_pool, _ = rp.digest_window(RUN, "o/r", CATEGORY)
    assert (n_selected, n_pool, len(links)) == (2, 5, 6)


def test_chinese_is_written_as_is_not_as_unicode_escapes(monkeypatch, capsys):
    """基準檔是給人讀、給 git diff 比的；逸出成 \\uXXXX 就都看不懂。"""
    _, out, _ = _list(monkeypatch, capsys)
    assert "道安新聞二" in out and "\\u" not in out


@pytest.mark.parametrize("argv", [["--list"], ["--week", WEEK]])
def test_list_and_week_must_come_together_and_nothing_else_runs_first(monkeypatch, capsys, argv):
    """用法錯誤在碰 gh、資料庫之前就結束；兩個陷阱函式被碰到就是順序錯了。"""
    def trap(*a, **k):
        raise AssertionError("用法錯誤之前不該碰 gh 或資料庫")
    monkeypatch.setattr(rp.subprocess, "run", trap)
    monkeypatch.setattr(rp, "digest_config", trap)
    monkeypatch.setattr(sys, "argv", ["replay_digest_pool.py", RUN, *argv])
    with pytest.raises(SystemExit) as e:
        rp.main()
    assert e.value.code == 2 and "要一起給" in capsys.readouterr().err


def test_default_mode_output_and_queries_are_unchanged(monkeypatch, capsys):
    """沒帶 --list：表頭四行照舊在 stdout、stderr 空、不讀已發布報告。"""
    db = _FakeDB()
    out, err = _run(monkeypatch, capsys, [], db=db)
    assert out.splitlines()[:4] == [
        f"套用設定：quality_floor=0.2 max_articles=15 include_categories=['{SIBLING}']",
        "從 log 還原 6 條被標記的連結",
        "DB 取回 5 篇（已濾掉非本池類別）",
        f"重建池組成：{CATEGORY} 2 ＋ {SIBLING} 3 = 5",
    ]
    assert "現行(不匯流): pool=2" in out and "匯流: pool=5" in out and err == ""
    assert set(db.touched) == {"articles"}


def test_zero_overlap_with_the_published_links_exits_without_json(monkeypatch, capsys):
    """報告引用的連結沒有一篇在池裡：週與 run 對錯了，不能把整池標成沒選進還 exit 0（51cd3f8-1）。"""
    row = {**REAL, "source_article_links": [GONE]}
    with pytest.raises(SystemExit) as e:
        _run(monkeypatch, capsys, ["--list", "--week", WEEK], db=_FakeDB(reports=[row]))
    assert isinstance(e.value.code, str) and WEEK in e.value.code and RUN in e.value.code
    assert capsys.readouterr().out == ""


def test_composition_format_is_the_producers(monkeypatch):
    """池組成行的格式取自產出端原文；產出端改了字，這裡先紅。"""
    src = open(os.path.join(os.path.dirname(__file__), "..", "..", "src", "topic_scoring.py"),
               encoding="utf-8").read()
    assert f'"{_COMPOSITION_FMT}"' in src


@pytest.mark.parametrize("logged, word", [(REBUILT, "相同"), (f"{CATEGORY} 3 ＋ {SIBLING} 2", "不同")])
def test_logged_pool_composition_is_compared_per_category(monkeypatch, capsys, logged, word):
    """池總數相同、各類別篇數不同也要分得出來（51cd3f8-2）；不一致只報告，stdout 照樣完整。"""
    other = "x INFO " + _COMPOSITION_FMT % ("機車事故", "機車事故 9", 9)
    records, _, err = _list(monkeypatch, capsys, log=other + "\n" + _log(composition=logged))
    assert f"池組成：重建 {REBUILT} = 5／log {logged} = 5 → {word}" in err.splitlines()
    assert len(records) == 5


def test_missing_logged_composition_is_said_not_skipped(monkeypatch, capsys):
    records, _, err = _list(monkeypatch, capsys)
    assert f"池組成：log 沒有「digest[{CATEGORY}] 池組成」行，無從逐類比對" in err.splitlines()
    assert len(records) == 5


def test_composition_line_at_the_very_start_of_the_log_still_counts(monkeypatch, capsys):
    records, _, err = _list(monkeypatch, capsys, log=_COMPOSITION_FMT % (CATEGORY, REBUILT, 5) + "\n" + _log())
    assert f"池組成：重建 {REBUILT} = 5／log {REBUILT} = 5 → 相同" in err.splitlines()
