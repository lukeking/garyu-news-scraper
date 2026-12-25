"""`measure_digest_relevance.py`（spec 022）：rulings（T008）用真的判斷入口判裁定集與三篇樣本，印不一致的列與彙總；
replay（T015）拿基準那幾週的池跑真的判斷與選材，對基準算選進的離題與誤殺。
邊界只換資料庫、裁定檔、基準檔、pipeline 設定與 requests.post（假回應照 prompt 裡的標題給判定），判斷、prompt、解析、選材都跑真的。"""
import json
import logging
import os
import re
import subprocess
import sys
from types import SimpleNamespace

import pytest

_REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
_SCRIPTS = os.path.join(_REPO, "scripts")
sys.path.insert(0, _REPO)
sys.path.insert(0, _SCRIPTS)

import measure_digest_relevance as m  # noqa: E402
import src.pipeline_config as pipeline_config  # noqa: E402
import src.storage as storage  # noqa: E402
from src import analyzer  # noqa: E402

FAKE_KEY = "fake-not-a-real-key"
BASE = "gemini-3.8-flash"
MODEL_LINE = "相關性判斷的模型設定：模型尾段=flash（來源：GEMINI_MODEL_NAME）"
LONG_MARK = "摘要超過 400 字，判斷只看到前 400 字"
TITLE_ONLY_MARK = "判斷只看得到標題"
SAME = object()


def _title(n):
    return f"測試裁定{n:02d} 交通新聞 - 測試報"


def _week(n):
    return f"2026-10-{n:02d}" if n < 32 else "2026-12-07"


def _normal(n):
    return f"摘要內文{n:02d}：交通部公告新制，自下個月起調整機車考照規則，並說明申請流程與注意事項。"


# 編號、依據、裁定、假判斷、資料庫的摘要（None 是空值，SAME 是跟標題一樣）；全文的兩列夾在中間
ROWS = [
    (1, "標題", "離題", "離題", ""),
    (2, "摘要", "離題", "切題", "甲" * 401),
    (3, "標題", "切題", "離題", "normal"),
    (91, "全文", "離題", "離題", "normal"),
    (4, "摘要", "離題", "離題", "normal"),
    (5, "摘要", "切題", "切題", "normal"),
    (6, "摘要", "離題", "切題", "乙" * 400),
    (7, "標題", "離題", "切題", SAME),
    (8, "摘要", "離題", "離題", "丙" * 401),
    (92, "全文", "切題", "切題", "normal"),
    (9, "摘要", "離題", "切題", "normal"),
    (10, "標題", "離題", "離題", None),
    (11, "摘要", "離題", "離題", "normal"),
    (12, "摘要", "離題", "離題", "normal"),
    (13, "標題", "離題", "切題", "normal"),
    (14, "摘要", "離題", "切題", "normal"),
]
FULL_TEXT = (91, 92)
SAMPLE_ROWS = [  # 樣本的標題、假判斷、資料庫的摘要：第二篇故意跟預期不同，也只有標題
    ("樣本一 食安會報 - 測試報", "離題", "normal"),
    ("樣本二 科技執法抓垃圾 - 測試報", "切題", SAME),
    ("樣本三 機車修法 - 測試報", "切題", "normal"),
]


def _ruling(n, basis, ruling):
    return {"week": _week(n), "title": _title(n), "link": f"https://r.test/{n}", "ruling": ruling,
            "reason": f"裁定理由{n:02d}", "basis": basis, "decided": "2026-12-13"}


def _summary_of(n, kind):
    return {"normal": _normal(n)}.get(kind, _title(n) if kind is SAME else kind)


def _db_rows(rows=ROWS):
    articles = [{"link": f"https://r.test/{n}", "title": _title(n), "summary": _summary_of(n, kind)}
                for n, _, _, _, kind in rows]
    for i, ((link, _, _), (title, _, kind)) in enumerate(zip(m.SAMPLES, SAMPLE_ROWS)):
        articles.append({"link": link, "title": title, "summary": title if kind is SAME else _normal(70 + i)})
    return articles


def _verdicts(rows=ROWS):
    out = {_title(n): (verdict, f"判斷理由{n:02d}") for n, _, _, verdict, _ in rows}
    for i, (title, verdict, _) in enumerate(SAMPLE_ROWS):
        out[title] = (verdict, f"樣本理由{i + 1}")
    return out


class _Resp:
    headers = {}
    text = ""

    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body


def _ok(text):
    return _Resp(200, {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]})


class _Query:
    def __init__(self, db, rows):
        self.db, self.rows, self.cols, self.batch = db, rows, None, None

    def select(self, cols):
        self.db.calls.append(("select", cols))
        self.cols = cols.split(",")
        return self

    def in_(self, key, values):
        self.db.calls.append(("in_", key, list(values)))
        self.batch = (key, set(values))
        return self

    def execute(self):
        self.db.calls.append(("execute",))
        rows = [r for r in self.rows if not self.batch or r[self.batch[0]] in self.batch[1]]
        return SimpleNamespace(data=[{c: r.get(c) for c in self.cols} for r in rows])

    def __getattr__(self, name):  # insert、update、upsert、delete 也記下來，唯讀的斷言才看得到
        def record(*a, **k):
            self.db.calls.append((name,))
            return self
        return record


class _FakeDB:
    def __init__(self, articles):
        self.articles, self.calls = articles, []

    def table(self, name):
        self.calls.append(("table", name))
        return _Query(self, self.articles if name == "articles" else [])


@pytest.fixture(autouse=True)
def gem(monkeypatch, tmp_path):
    """真的 .env 不載、真的資料庫與 Gemini 不碰；假回應照 prompt 裡每篇的標題查 verdicts，fail 裡的第幾次請求回 500。"""
    monkeypatch.setattr(m, "_ENV_FILE", str(tmp_path / "no-such.env"))
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    monkeypatch.setenv("GEMINI_MAX_RETRIES", "1")
    for name in ("GEMINI_MODEL_RELEVANCE", "GEMINI_MAX_OUTPUT_TOKENS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(analyzer, "GEMINI_MODEL", BASE)
    monkeypatch.setattr(analyzer.time, "sleep", lambda _s: None)
    g = SimpleNamespace(prompts=[], fail=set(), verdicts=_verdicts(), db=_FakeDB(_db_rows()), tmp=tmp_path)

    def fake_post(url, **kwargs):
        g.prompts.append(kwargs["json"]["contents"][0]["parts"][0]["text"])
        if len(g.prompts) in g.fail:
            return _Resp(500, {})
        items = [{"id": i, "verdict": g.verdicts[t][0], "reason": g.verdicts[t][1]}
                 for i, t in enumerate(_titles(g.prompts[-1]), 1)]
        return _ok(json.dumps(items, ensure_ascii=False))

    monkeypatch.setattr(analyzer.requests, "post", fake_post)
    monkeypatch.setattr(storage, "_get_client", lambda: g.db)
    return g


def _titles(prompt):
    return re.findall(r"^\[\d+\] 標題：(.*)$", prompt, re.M)


def _write_rulings(g, monkeypatch, rows):
    path = g.tmp / "rulings.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    monkeypatch.setattr(m, "RULINGS_FILE", str(path))


def _run(g, monkeypatch, capsys, rows=ROWS, rulings=None):
    _write_rulings(g, monkeypatch, rulings or [_ruling(n, basis, ruling) for n, basis, ruling, _, _ in rows])
    code = m.main(["rulings"])
    out, err = capsys.readouterr()
    return code, out, err


def _section(out, head):
    lines = out.splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith(head))
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("===")), len(lines))
    return lines[start], lines[start + 1:end]


def _row_line(n, direction, *marks):
    return "｜".join([_week(n), _title(n), direction, f"判斷原因：判斷理由{n:02d}", *marks])


def test_fixture_preconditions():
    only = {n: analyzer._is_title_only_article({"title": _title(n), "summary": _summary_of(n, k)})
            for n, _, _, _, k in ROWS}
    assert [n for n, flag in only.items() if flag] == [1, 7, 10]
    assert [n for n, _, _, _, k in ROWS if len(_summary_of(n, k) or "") > 400] == [2, 8]
    assert len(_summary_of(6, "乙" * 400)) == 400
    assert analyzer.RELEVANCE_SUMMARY_CHARS == 400


# ── 送判的範圍與分批 ──────────────────────────────────────────────────────────

def test_full_text_rows_are_never_sent(gem, monkeypatch, capsys):
    """全文的兩列在資料庫有，判斷要是收到它們，標題就會出現在 prompt。"""
    code, _, _ = _run(gem, monkeypatch, capsys)
    assert code == 0 and len(gem.prompts) == 3
    sent = "\n".join(gem.prompts)
    for n in FULL_TEXT:
        assert _title(n) not in sent
    assert sorted(t for p in gem.prompts[:2] for t in _titles(p)) == sorted(
        _title(n) for n, basis, _, _, _ in ROWS if basis != "全文")


def test_every_batch_is_judged_for_the_policy_digest_label(gem, monkeypatch, capsys):
    _run(gem, monkeypatch, capsys)
    assert [p.splitlines()[0][:12] for p in gem.prompts] == ["以下是「道安政策」彙整的"] * 3


def test_the_judge_gets_the_database_title_and_summary(gem, monkeypatch, capsys):
    _run(gem, monkeypatch, capsys)
    assert f"[2] 標題：{_title(2)}\n    摘要：{'甲' * 400}\n" in gem.prompts[0]
    assert f"標題：{_title(4)}\n    摘要：{_normal(4)}" in gem.prompts[0]
    assert f"標題：{_title(7)}\n    摘要：（僅標題）" in gem.prompts[0]


def test_five_rows_split_three_then_two_in_file_order_then_the_samples(gem, monkeypatch, capsys):
    rows = [r for r in ROWS if r[0] in (4, 91, 1, 5, 2, 3)]
    code, _, _ = _run(gem, monkeypatch, capsys, rows=rows)
    assert code == 0
    assert [_titles(p) for p in gem.prompts] == [
        [_title(1), _title(2), _title(3)], [_title(4), _title(5)], [t for t, _, _ in SAMPLE_ROWS]]


# ── 不一致的列與彙總 ──────────────────────────────────────────────────────────

def test_disagreeing_rows_are_listed_under_their_basis_with_direction(gem, monkeypatch, capsys):
    _, out, _ = _run(gem, monkeypatch, capsys)
    head, lines = _section(out, "=== 跟裁定不一致：標題")
    assert head == "=== 跟裁定不一致：標題（3 列）==="
    assert lines == [_row_line(3, "切題 → 離題"), _row_line(7, "離題 → 切題", TITLE_ONLY_MARK),
                     _row_line(13, "離題 → 切題")]
    head, lines = _section(out, "=== 跟裁定不一致：摘要")
    assert head == "=== 跟裁定不一致：摘要（4 列）==="
    assert lines == [_row_line(2, "離題 → 切題", LONG_MARK), _row_line(6, "離題 → 切題"),
                     _row_line(9, "離題 → 切題"), _row_line(14, "離題 → 切題")]


def test_agreeing_rows_are_not_listed(gem, monkeypatch, capsys):
    _, out, _ = _run(gem, monkeypatch, capsys)
    assert _title(3) in out and _title(2) in out
    for n in (1, 4, 5, 8, 10, 11, 12, 91, 92):
        assert _title(n) not in out


def test_the_400_char_mark_is_for_401_not_400(gem, monkeypatch, capsys):
    _, out, _ = _run(gem, monkeypatch, capsys)
    by_title = {l.split("｜")[1]: l for l in out.splitlines() if l.count("｜") >= 3}
    assert by_title[_title(2)].endswith("｜" + LONG_MARK)
    assert "400 字" not in by_title[_title(6)]


def test_summary_counts(gem, monkeypatch, capsys):
    code, out, _ = _run(gem, monkeypatch, capsys)
    _, lines = _section(out, "=== 裁定集彙總")
    assert code == 0 and lines == [
        "判了 14/14 列", "判斷沒有執行的批（含樣本那批）0/3",
        "標題：一致 2、不一致 3", "摘要：一致 5、不一致 4",
        "切題判成離題 1 列", "離題判成切題 6 列",
        "摘要超過 400 字 2/14 列", "判斷只看得到標題 3/14 列",
    ]


def test_header_says_what_is_sent_and_what_is_not(gem, monkeypatch, capsys):
    _, out, _ = _run(gem, monkeypatch, capsys)
    assert out.splitlines()[:2] == ["裁定集送判 14 列（標題 5、摘要 9），全文 2 列不送判（判斷看不到全文）",
                                    "樣本 3 篇（FR-010）"]


def test_summaries_text_is_never_printed(gem, monkeypatch, capsys):
    _, out, err = _run(gem, monkeypatch, capsys)
    assert _row_line(2, "離題 → 切題", LONG_MARK) in out.splitlines()
    for n, _, _, _, kind in ROWS:
        summary = _summary_of(n, kind)
        if summary and summary != _title(n):
            assert summary[:20] not in out + err
    assert "摘要內文7" not in out + err


def test_model_line_once_per_batch_and_each_batch_says_it_ran(gem, monkeypatch, capsys):
    _, out, _ = _run(gem, monkeypatch, capsys)
    lines = out.splitlines()
    assert lines.count(MODEL_LINE) == 3
    assert [l for l in lines if l.startswith("第 ")] == [
        "第 1 批（裁定集 7 列）判斷有執行", "第 2 批（裁定集 7 列）判斷有執行", "第 3 批（樣本 3 篇）判斷有執行"]


def test_only_the_analyzer_logger_reaches_stdout(gem, monkeypatch, capsys):
    """資料庫 client 與 httpx 的 INFO 行帶資料庫網址與文章連結，不能跟著印進留下來的輸出。"""
    def client():
        logging.getLogger(storage.__name__).info("Supabase client 初始化成功：https://db.test")
        logging.getLogger("httpx").info("HTTP Request: GET https://db.test/rest/v1/articles")
        return gem.db

    monkeypatch.setattr(storage, "_get_client", client)
    code, out, _ = _run(gem, monkeypatch, capsys)
    assert code == 0 and out.splitlines().count(MODEL_LINE) == 3
    assert "https://db.test" not in out


def test_the_log_handler_does_not_outlive_its_run(gem, monkeypatch, capsys):
    """main() 結束要拿掉自己接上的 handler：留著的話，同一個行程再跑一次，模型行就印兩遍。"""
    assert _run(gem, monkeypatch, capsys)[1].splitlines().count(MODEL_LINE) == 3
    assert _run(gem, monkeypatch, capsys)[1].splitlines().count(MODEL_LINE) == 3


def test_a_failed_batch_is_not_counted_and_the_other_still_is(gem, monkeypatch, capsys):
    """第 2 批回 500：它的 7 列算沒判，不算一致也不算不一致；第 1 批與樣本照算，exit 0。"""
    gem.fail = {2}
    code, out, _ = _run(gem, monkeypatch, capsys)
    lines = out.splitlines()
    assert code == 0 and lines.count(MODEL_LINE) == 3
    assert [l for l in lines if l.startswith("第 ")] == [
        "第 1 批（裁定集 7 列）判斷有執行", "第 2 批（裁定集 7 列）判斷沒有執行：呼叫失敗",
        "第 3 批（樣本 3 篇）判斷有執行"]
    assert _section(out, "=== 跟裁定不一致：標題")[1] == [
        _row_line(3, "切題 → 離題"), _row_line(7, "離題 → 切題", TITLE_ONLY_MARK)]
    assert _section(out, "=== 跟裁定不一致：摘要")[1] == [
        _row_line(2, "離題 → 切題", LONG_MARK), _row_line(6, "離題 → 切題")]
    for n in (9, 13, 14):
        assert _title(n) not in out
    assert _section(out, "=== 裁定集彙總")[1] == [
        "判了 7/14 列", "判斷沒有執行的批（含樣本那批）1/3",
        "標題：一致 1、不一致 2", "摘要：一致 2、不一致 2",
        "切題判成離題 1 列", "離題判成切題 3 列",
        "摘要超過 400 字 2/14 列", "判斷只看得到標題 3/14 列",
    ]
    assert _section(out, "=== 樣本")[1][-1] == "樣本相符 2/3"


def test_zero_disagreements_still_print_both_headers(gem, monkeypatch, capsys):
    gem.verdicts.update({_title(n): (ruling, "同裁定") for n, _, ruling, _, _ in ROWS})
    _, out, _ = _run(gem, monkeypatch, capsys)
    assert _section(out, "=== 跟裁定不一致：標題") == ("=== 跟裁定不一致：標題（0 列）===", [])
    assert _section(out, "=== 跟裁定不一致：摘要") == ("=== 跟裁定不一致：摘要（0 列）===", [])


# ── 樣本 ──────────────────────────────────────────────────────────────────────

def test_samples_are_the_three_fr010_articles():
    assert m.SAMPLES == (
        ("https://news.google.com/rss/articles/CBMib0FVX3lxTE5GaXVJMzZrbzRHS3NFQzVHM3Rsb0ljdC1KSHNwc1BDMm9XUEhJTC1EWHNDTkF6bFpjcVBKcllVTGctWWNOZ1A0U0YzdHE0WDRBVkV1d2ozMEJBXzYyN2tSN0NrRDZMWDZRVlVTVThDcw?oc=5",
         "07-27 食安會報", "離題"),
        ("https://n.yam.com/Article/20261026249515", "11-05 嘉義科技執法抓垃圾", "離題"),
        ("https://www.storm.mg/lifestyle/11148634", "08-31 駕艙機車修法稿", "切題"),
    )
    tasks = open(os.path.join(_REPO, "specs", "022-policy-digest-relevance", "tasks.md"), encoding="utf-8").read()
    for link, _, _ in m.SAMPLES:
        assert f"`{link}`" in tasks


def test_samples_print_expected_and_verdict_for_each_link(gem, monkeypatch, capsys):
    _, out, _ = _run(gem, monkeypatch, capsys)
    assert _titles(gem.prompts[2]) == [t for t, _, _ in SAMPLE_ROWS]
    head, lines = _section(out, "=== 樣本")
    assert head == "=== 樣本（FR-010）==="
    assert lines == [
        f"07-27 食安會報｜{SAMPLE_ROWS[0][0]}｜預期 離題 → 判 離題｜相符｜判斷原因：樣本理由1",
        f"11-05 嘉義科技執法抓垃圾｜{SAMPLE_ROWS[1][0]}｜預期 離題 → 判 切題｜不符｜判斷原因：樣本理由2｜{TITLE_ONLY_MARK}",
        f"08-31 駕艙機車修法稿｜{SAMPLE_ROWS[2][0]}｜預期 切題 → 判 切題｜相符｜判斷原因：樣本理由3",
        "樣本相符 2/3",
    ]


def test_a_failed_samples_batch_says_not_run(gem, monkeypatch, capsys):
    gem.fail = {3}
    code, out, _ = _run(gem, monkeypatch, capsys)
    assert code == 0
    assert "第 3 批（樣本 3 篇）判斷沒有執行：呼叫失敗" in out.splitlines()
    assert _section(out, "=== 樣本")[1] == ["樣本判斷沒有執行：呼叫失敗"]
    assert _section(out, "=== 裁定集彙總")[1][:2] == ["判了 14/14 列", "判斷沒有執行的批（含樣本那批）1/3"]


# ── 輸入不合：exit 2，一次都不呼叫 ───────────────────────────────────────────

def _drift_unknown_basis(rows, db):
    rows[2]["basis"] = "內文"
    return "第 3 行的 basis 是 '內文'"


def _drift_missing_field(rows, db):
    del rows[4]["decided"]
    return "第 5 行缺欄位：decided"


def _drift_bad_ruling(rows, db):
    rows[0]["ruling"] = "無法判斷"
    return "第 1 行的 ruling 是 '無法判斷'"


def _drift_missing_link(rows, db):
    db.articles[:] = [a for a in db.articles if a["link"] != "https://r.test/9"]
    return "https://r.test/9"


def _drift_missing_sample(rows, db):
    db.articles[:] = [a for a in db.articles if a["link"] != m.SAMPLES[1][0]]
    return m.SAMPLES[1][0]


def _drift_two_differing_rows(rows, db):
    db.articles.append({"link": "https://r.test/4", "title": "改過的標題", "summary": _normal(4)})
    return "https://r.test/4"


@pytest.mark.parametrize("drift, words", [
    (_drift_unknown_basis, "不是 標題／摘要／全文"),
    (_drift_missing_field, "缺欄位"),
    (_drift_bad_ruling, "不是 切題／離題"),
    (_drift_missing_link, "資料庫找不到 1 個連結"),
    (_drift_missing_sample, "資料庫找不到 1 個連結"),
    (_drift_two_differing_rows, "標題或摘要不同"),
], ids=["unknown-basis", "missing-field", "bad-ruling", "missing-link", "missing-sample", "differing-rows"])
def test_input_drift_exits_2_before_any_judge_call(gem, monkeypatch, capsys, drift, words):
    rows = [_ruling(n, basis, ruling) for n, basis, ruling, _, _ in ROWS]
    where = drift(rows, gem.db)
    code, out, err = _run(gem, monkeypatch, capsys, rulings=rows)
    assert code == 2 and gem.prompts == []
    assert words in err and where in err
    assert MODEL_LINE not in out


def test_lines_that_are_not_json_objects_exit_2_before_any_judge_call(gem, monkeypatch, capsys):
    rows = [json.dumps(_ruling(n, basis, ruling), ensure_ascii=False) for n, basis, ruling, _, _ in ROWS]
    path = gem.tmp / "rulings.jsonl"
    path.write_text("\n".join([rows[0], "not json at all", "[1]", *rows[1:]]) + "\n", encoding="utf-8")
    monkeypatch.setattr(m, "RULINGS_FILE", str(path))
    code = m.main(["rulings"])
    out, err = capsys.readouterr()
    assert code == 2 and gem.prompts == [] and MODEL_LINE not in out
    assert "第 2 行不是 JSON 物件" in err and "第 3 行不是 JSON 物件" in err


def test_blank_lines_in_the_rulings_file_are_skipped(gem, monkeypatch, capsys):
    rows = [json.dumps(_ruling(n, basis, ruling), ensure_ascii=False) for n, basis, ruling, _, _ in ROWS]
    path = gem.tmp / "rulings.jsonl"
    path.write_text("\n".join([rows[0], "", "   ", *rows[1:]]) + "\n\n", encoding="utf-8")
    monkeypatch.setattr(m, "RULINGS_FILE", str(path))
    code = m.main(["rulings"])
    out, _ = capsys.readouterr()
    assert code == 0 and "判了 14/14 列" in out.splitlines()


def test_a_single_kept_row_is_one_ruling_batch_then_the_samples(gem, monkeypatch, capsys):
    code, out, _ = _run(gem, monkeypatch, capsys, rows=[r for r in ROWS if r[0] in (3, 91)])
    assert code == 0 and [_titles(p) for p in gem.prompts] == [[_title(3)], [t for t, _, _ in SAMPLE_ROWS]]
    assert [l for l in out.splitlines() if l.startswith("第 ")] == [
        "第 1 批（裁定集 1 列）判斷有執行", "第 2 批（樣本 3 篇）判斷有執行"]


def test_differing_rows_are_shown_without_their_summary_text(gem, monkeypatch, capsys):
    rows = [_ruling(n, basis, ruling) for n, basis, ruling, _, _ in ROWS]
    _drift_two_differing_rows(rows, gem.db)
    _, _, err = _run(gem, monkeypatch, capsys, rulings=rows)
    assert "改過的標題" in err and _title(4) in err
    assert f"摘要 {len(_normal(4))} 字" in err and _normal(4)[:20] not in err


def test_identical_duplicate_rows_collapse_to_one(gem, monkeypatch, capsys):
    gem.db.articles.append(dict(next(a for a in gem.db.articles if a["link"] == "https://r.test/4")))
    code, _, _ = _run(gem, monkeypatch, capsys)
    assert code == 0
    assert sum(t == _title(4) for p in gem.prompts for t in _titles(p)) == 1


# ── 資料庫唯讀 ────────────────────────────────────────────────────────────────

def test_database_reads_are_read_only_and_in_batches_of_ten(gem, monkeypatch, capsys):
    _run(gem, monkeypatch, capsys)
    calls = gem.db.calls
    assert {c[0] for c in calls} <= {"table", "select", "in_", "execute"}
    assert {c[1] for c in calls if c[0] == "table"} == {"articles"}
    assert {c[1] for c in calls if c[0] == "select"} == {"link,title,summary"}
    batches = [c[2] for c in calls if c[0] == "in_"]
    assert [len(b) for b in batches] == [10, 7]
    wanted = [f"https://r.test/{n}" for n, basis, _, _, _ in ROWS if basis != "全文"] + [s[0] for s in m.SAMPLES]
    assert [link for b in batches for link in b] == wanted


# ── 真的裁定檔 ────────────────────────────────────────────────────────────────

def test_real_rulings_file_keeps_74_title_or_summary_rows_and_excludes_4_full_text():
    kept, skipped = m.load_rulings(m.RULINGS_FILE)
    assert (len(kept), len(skipped)) == (74, 4)
    assert sorted({r["basis"] for r in kept}) == ["摘要", "標題"]
    assert [r["basis"] for r in kept].count("標題") == 23
    assert {r["basis"] for r in skipped} == {"全文"}


# ── 載入順序 ──────────────────────────────────────────────────────────────────

def _child(code, tmp_path):
    env = {k: v for k, v in os.environ.items()
           if k not in ("GEMINI_MODEL_NAME", "GEMINI_MODEL_RELEVANCE", "GEMINI_API_KEY")}
    done = subprocess.run([sys.executable, "-B", "-c", code], env=env, cwd=str(tmp_path),
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def test_importing_the_script_neither_imports_the_analyzer_nor_loads_an_env_file(tmp_path):
    code = (
        "import os, sys\n"
        f"sys.path.insert(0, {_SCRIPTS!r})\n"
        "import dotenv\n"
        "calls = []\n"
        "dotenv.load_dotenv = lambda *a, **k: calls.append(a)\n"
        "before = set(os.environ)\n"
        "import measure_digest_relevance\n"
        "print('src.analyzer' in sys.modules, len(calls), set(os.environ) == before)\n"
    )
    assert _child(code, tmp_path) == "False 0 True"


def test_the_env_file_is_loaded_before_the_analyzer_reads_its_model(tmp_path):
    """analyzer 在 import 時就從 GEMINI_MODEL_NAME 定預設模型；先 import 再載 .env，判斷就用內建的預設模型。"""
    env_file = tmp_path / "probe.env"
    env_file.write_text("GEMINI_MODEL_NAME=gemini-probe-model\n", encoding="utf-8")
    code = (
        "import sys\n"
        f"sys.path.insert(0, {_SCRIPTS!r})\n"
        "import measure_digest_relevance as m\n"
        f"m._ENV_FILE = {str(env_file)!r}\n"
        "print(m.load_env_and_analyzer().GEMINI_MODEL)\n"
    )
    assert _child(code, tmp_path) == "gemini-probe-model"


def test_main_loads_env_and_analyzer_before_reading_anything(gem, monkeypatch, capsys):
    order = []
    real = m.load_env_and_analyzer
    monkeypatch.setattr(m, "load_env_and_analyzer", lambda: order.append("env") or real())
    monkeypatch.setattr(storage, "_get_client", lambda: order.append("db") or gem.db)
    code, _, _ = _run(gem, monkeypatch, capsys)
    assert code == 0 and order[0] == "env" and order.count("env") == 1 and "db" in order


def test_help_does_not_load_env_or_touch_the_database(gem, monkeypatch, capsys):
    monkeypatch.setattr(m, "load_env_and_analyzer", lambda: pytest.fail("--help 不該載 .env"))
    with pytest.raises(SystemExit) as e:
        m.main(["rulings", "--help"])
    assert e.value.code == 0 and gem.db.calls == [] and gem.prompts == []
    assert "relevance-rulings.jsonl" in capsys.readouterr().out


# ── 重播（T015）──────────────────────────────────────────────────────────────

CATEGORY = "道安政策"
CFG = {"quality_floor": 0.4, "max_articles": 4, "trigger_count": 2, "include_categories": ["科技執法"]}
WEEK_A, WEEK_B = "2026-11-02", "2026-11-09"
RUNS = {WEEK_A: "111", WEEK_B: "222"}
POOL_COLUMNS = "link,title,source,major_category,initial_quality_score,summary"
# 編號、週、類別、品質分數、資料庫的摘要、基準判定、當時有沒有選進、假判斷
# （None：32 的分數低於設定的下限 0.4、高於程式預設的 0.18，不該送判；下限沒照設定就會送）
POOL = [
    (21, WEEK_A, "道安政策", 0.95, "normal", "離題", True, "離題"),
    (22, WEEK_A, "科技執法", 0.90, SAME, "切題", True, "離題"),
    (23, WEEK_A, "道安政策", 0.85, SAME, "切題", True, "切題"),
    (24, WEEK_A, "道安政策", 0.80, "normal", "切題", True, "離題"),
    (25, WEEK_A, "科技執法", 0.75, "normal", "離題", False, "切題"),
    (26, WEEK_A, "道安政策", 0.70, None, "離題", False, "切題"),
    (27, WEEK_A, "道安政策", 0.65, "", "切題", False, "離題"),
    (28, WEEK_A, "道安政策", 0.60, "normal", "離題", False, "切題"),
    (29, WEEK_A, "道安政策", 0.55, "normal", "切題", False, "切題"),
    (30, WEEK_A, "科技執法", 0.50, SAME, "離題", False, "離題"),
    (31, WEEK_A, "道安政策", 0.45, SAME, "切題", False, "離題"),
    (32, WEEK_A, "道安政策", 0.30, SAME, "切題", False, None),
    (41, WEEK_B, "道安政策", 0.90, "normal", "切題", True, "切題"),
    (42, WEEK_B, "道安政策", 0.80, "normal", "切題", True, "切題"),
    (43, WEEK_B, "科技執法", 0.70, SAME, "切題", True, "切題"),
    (44, WEEK_B, "道安政策", 0.60, "normal", "離題", True, "離題"),
    (45, WEEK_B, "道安政策", 0.50, "normal", "離題", False, "離題"),
]
REPLAY_HEAD = [
    "基準 17 列、2 週，套用改判 1 列",
    "套用設定：quality_floor=0.4 max_articles=4 include_categories=['科技執法']",
    "2026-11-02（run 111）：池 12 篇（只有標題 7）、有效池 11 篇；現行選材 4 篇跟當時選進的相同",
    "2026-11-09（run 222）：池 5 篇（只有標題 1）、有效池 5 篇；現行選材 4 篇跟當時選進的相同",
]
SUMMARY_A = "2026-11-02｜選進的離題 3（只依標題 1、有摘要 2；當時 1）｜誤殺 4（只依標題 3、有摘要 1）｜排除 6/11"
SUMMARY_B = "2026-11-09｜選進的離題 1（只依標題 0、有摘要 1；當時 2）｜誤殺 0（只依標題 0、有摘要 0）｜排除 2/5"


def _link(n):
    return f"https://r.test/{n}"


def _source(n):
    return "甲報" if n % 2 else "乙報"


def _pool_rows():
    return [{"link": _link(n), "title": _title(n), "source": _source(n), "major_category": cat,
             "initial_quality_score": q, "summary": _summary_of(n, kind)} for n, _, cat, q, kind, _, _, _ in POOL]


def _baseline():
    """檔案順序故意反過來（後面的週、低分的在前），重播要自己照週次與分數排。"""
    return [{"week": week, "run": RUNS[week], "title": _title(n), "link": _link(n), "selected": selected,
             "verdict": base, "reason": f"基準理由{n}", "basis": "摘要", "judged_by": "agent", "reviewed": False}
            for n, week, _, _, _, base, selected, _ in reversed(POOL)]


def _revisions():
    return [{"week": WEEK_B, "title": _title(41), "link": _link(41), "from": "切題", "to": "離題",
             "reason": "改判理由", "decided": "2026-12-14"}]


def _jsonl(rows):
    return rows if isinstance(rows, str) else "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def _replay(g, monkeypatch, capsys, *argv, baseline=None, revisions=None, pool=None, cfg=CFG, verdicts=None):
    for name, attr, rows in (("baseline.jsonl", "BASELINE_FILE", _baseline() if baseline is None else baseline),
                             ("revisions.jsonl", "REVISIONS_FILE", _revisions() if revisions is None else revisions)):
        (g.tmp / name).write_text(_jsonl(rows), encoding="utf-8")
        monkeypatch.setattr(m, attr, str(g.tmp / name))
    g.db.articles[:] = _pool_rows() if pool is None else pool
    g.verdicts.update({_title(n): (v, f"判斷理由{n:02d}") for n, *_, v in POOL if v})
    g.verdicts.update(verdicts or {})
    monkeypatch.setattr(pipeline_config, "load_pipeline_config",
                        lambda *a, **k: {"category_digest": {CATEGORY: cfg} if cfg else {}})
    code = m.main(["replay", *argv])
    out, err = capsys.readouterr()
    return code, out, err


def _pool_line(n, kind, *marks):
    week = next(w for k, w, *_ in POOL if k == n)
    return "｜".join([week, kind, _title(n), _source(n), f"判斷原因：判斷理由{n:02d}", *marks, _link(n)])


def test_replay_fixture_preconditions():
    only = [n for n, _, _, _, kind, *_ in POOL
            if analyzer._is_title_only_article({"title": _title(n), "summary": _summary_of(n, kind)})]
    assert only == [22, 23, 26, 27, 30, 31, 32, 43]
    assert len({(week, q) for _, week, _, q, *_ in POOL}) == len(POOL)


def test_replay_judges_each_weeks_effective_pool_once_in_quality_order(gem, monkeypatch, capsys):
    """基準檔的順序是反的；送判的是有效池（低於品質下限的 32 不送），照分數由高到低，週次由早到晚。"""
    code, _, _ = _replay(gem, monkeypatch, capsys)
    assert code == 0
    assert [_titles(p) for p in gem.prompts] == [[_title(n) for n in range(21, 32)], [_title(n) for n in range(41, 46)]]
    assert [p.splitlines()[0][:12] for p in gem.prompts] == ["以下是「道安政策」彙整的"] * 2
    assert f"標題：{_title(26)}\n    摘要：（僅標題）" in gem.prompts[0]
    assert f"標題：{_title(25)}\n    摘要：{_normal(25)}" in gem.prompts[0]


def test_replay_prints_the_baseline_the_config_and_each_weeks_pool_first(gem, monkeypatch, capsys):
    _, out, _ = _replay(gem, monkeypatch, capsys)
    assert out.splitlines()[:5] == REPLAY_HEAD + ["重播 2 週，每週呼叫 1 次判斷"]


def test_replay_counts_selected_off_topic_and_false_kills_split_by_title_only(gem, monkeypatch, capsys):
    """23 是選進、只有標題、基準切題：只依標題要是數整批選進的會多 1；30 是排除、只有標題、基準離題：誤殺同理。"""
    _, out, _ = _replay(gem, monkeypatch, capsys)
    head, lines = _section(out, f"=== {WEEK_A}")
    assert head == "=== 2026-11-02（run 111）==="
    assert lines[:4] == [
        MODEL_LINE, "判斷有執行",
        "選進 4 篇：離題 3（只依標題 1、有摘要 2；當時選進的離題 1）",
        "排除 6/11：誤殺 4（只依標題 3、有摘要 1）、基準也是離題 2",
    ]


def test_replay_lists_selected_off_topic_then_every_excluded_article(gem, monkeypatch, capsys):
    _, out, _ = _replay(gem, monkeypatch, capsys)
    assert _section(out, f"=== {WEEK_A}")[1][4:] == [
        _pool_line(25, "選進的離題"), _pool_line(26, "選進的離題", "只依標題"), _pool_line(28, "選進的離題"),
        _pool_line(21, "排除", "基準離題"), _pool_line(22, "排除", "基準切題", "誤殺", "只依標題"),
        _pool_line(24, "排除", "基準切題", "誤殺"), _pool_line(27, "排除", "基準切題", "誤殺", "只依標題"),
        _pool_line(30, "排除", "基準離題", "只依標題"), _pool_line(31, "排除", "基準切題", "誤殺", "只依標題"),
    ]


def test_replay_applies_the_revisions_before_counting(gem, monkeypatch, capsys):
    """41 原判切題、改判離題：套用了才是選進的離題，當時選進的離題也多它一篇。這一週切題的只有 3 篇，不拿離題的補到 4。"""
    _, out, _ = _replay(gem, monkeypatch, capsys)
    assert _section(out, f"=== {WEEK_B}")[1] == [
        MODEL_LINE, "判斷有執行",
        "選進 3 篇：離題 1（只依標題 0、有摘要 1；當時選進的離題 2）",
        "排除 2/5：誤殺 0（只依標題 0、有摘要 0）、基準也是離題 2",
        _pool_line(41, "選進的離題"), _pool_line(44, "排除", "基準離題"), _pool_line(45, "排除", "基準離題"),
    ]
    _, out, _ = _replay(gem, monkeypatch, capsys, revisions=[])
    assert out.splitlines()[0] == "基準 17 列、2 週，套用改判 0 列"
    assert _section(out, f"=== {WEEK_B}")[1][2:] == [
        "選進 3 篇：離題 0（只依標題 0、有摘要 0；當時選進的離題 1）",
        "排除 2/5：誤殺 0（只依標題 0、有摘要 0）、基準也是離題 2",
        _pool_line(44, "排除", "基準離題"), _pool_line(45, "排除", "基準離題"),
    ]


def test_replay_applies_every_revision_and_says_how_many(gem, monkeypatch, capsys):
    """兩列改判：41 切題→離題、44 離題→切題。44 被排除而基準改成切題，算誤殺；當時選進的離題少它一篇。"""
    second = {"week": WEEK_B, "title": _title(44), "link": _link(44), "from": "離題", "to": "切題",
              "reason": "改判理由", "decided": "2026-12-20"}
    _, out, _ = _replay(gem, monkeypatch, capsys, revisions=_revisions() + [second])
    assert out.splitlines()[0] == "基準 17 列、2 週，套用改判 2 列"
    assert _section(out, f"=== {WEEK_B}")[1][2:] == [
        "選進 3 篇：離題 1（只依標題 0、有摘要 1；當時選進的離題 1）",
        "排除 2/5：誤殺 1（只依標題 0、有摘要 1）、基準也是離題 1",
        _pool_line(41, "選進的離題"), _pool_line(44, "排除", "基準切題", "誤殺"), _pool_line(45, "排除", "基準離題"),
    ]


def test_replay_summary_has_one_line_per_week(gem, monkeypatch, capsys):
    code, out, _ = _replay(gem, monkeypatch, capsys)
    assert code == 0 and _section(out, "=== 重播彙總") == (
        "=== 重播彙總 ===", ["判斷有執行 2/2 週", SUMMARY_A, SUMMARY_B])


def _fail_http(gem, monkeypatch):
    gem.fail = {2}
    return "呼叫失敗", {}


def _fail_contract(gem, monkeypatch):
    return "", {_title(44): ("不確定", "判定值不合契約")}


def _judge_wrapper(monkeypatch, on_week_b):
    real = analyzer.judge_digest_relevance
    monkeypatch.setattr(analyzer, "judge_digest_relevance", lambda articles, label: (
        on_week_b(real, articles, label) if articles[0]["link"] == _link(41) else real(articles, label)))


def _fail_raise(gem, monkeypatch):
    def boom(real, articles, label):
        raise RuntimeError("boom")

    _judge_wrapper(monkeypatch, boom)
    return "呼叫失敗：RuntimeError", {}


def _fail_misaligned(gem, monkeypatch):
    _judge_wrapper(monkeypatch, lambda real, articles, label: (real(articles, label)[0][::-1], ""))
    return "ValueError: 相關性判定對不上有效池", {}


@pytest.mark.parametrize("fail", [_fail_http, _fail_contract, _fail_raise, _fail_misaligned],
                         ids=["http-500", "bad-verdict-value", "judge-raises", "verdicts-misaligned"])
def test_replay_week_whose_judgment_did_not_run_is_marked_and_not_counted(gem, monkeypatch, capsys, fail):
    """第二週的判斷沒有執行：那一週不印篇數（印了誤殺會是 0），彙總標成不算數、給重跑的參數；第一週照算，exit 0。"""
    reason, verdicts = fail(gem, monkeypatch)
    code, out, _ = _replay(gem, monkeypatch, capsys, verdicts=verdicts)
    assert code == 0
    week_b = _section(out, f"=== {WEEK_B}")[1]
    assert re.fullmatch(rf"判斷沒有執行：{re.escape(reason)}.*（照現行選材，這一次不算數）", week_b[-1])
    assert not [l for l in week_b if l.startswith(("判斷有執行", "選進", "排除", WEEK_B))]
    summary = _section(out, "=== 重播彙總")[1]
    assert summary[:2] == ["判斷有執行 1/2 週", SUMMARY_A] and len(summary) == 4
    assert re.fullmatch(rf"{WEEK_B}｜判斷沒有執行，不算數：{re.escape(reason)}.*", summary[2])
    assert summary[3] == f"沒有執行的週要重跑：replay --week {WEEK_B}"
    assert "誤殺 0" not in out and _title(44) not in out


def test_replay_week_option_runs_only_those_weeks(gem, monkeypatch, capsys):
    code, out, _ = _replay(gem, monkeypatch, capsys, "--week", WEEK_B)
    assert code == 0 and [_titles(p) for p in gem.prompts] == [[_title(n) for n in range(41, 46)]]
    assert out.splitlines()[:4] == REPLAY_HEAD[:2] + REPLAY_HEAD[3:] + ["重播 1 週，每週呼叫 1 次判斷"]
    assert _section(out, "=== 重播彙總")[1] == ["判斷有執行 1/1 週", SUMMARY_B]
    assert [c[2] for c in gem.db.calls if c[0] == "in_"] == [[_link(n) for n in (45, 44, 43, 42, 41)]]


def test_replay_week_not_in_the_baseline_exits_2_before_reading_the_database(gem, monkeypatch, capsys):
    code, out, err = _replay(gem, monkeypatch, capsys, "--week", WEEK_B, "--week", "2026-01-05")
    assert code == 2 and gem.prompts == [] and gem.db.calls == [] and out == ""
    assert "基準沒有這幾週：2026-01-05（有的是 2026-11-02、2026-11-09）" in err


def test_replay_check_prints_the_inputs_and_never_calls_the_judge(gem, monkeypatch, capsys):
    code, out, _ = _replay(gem, monkeypatch, capsys, "--check")
    assert code == 0 and gem.prompts == []
    assert out.splitlines() == REPLAY_HEAD + ["--check：只檢查輸入，不呼叫判斷"]


def _drift_baseline_bad_verdict(b, r, p):
    b[0]["verdict"] = "無法判斷"
    return "baseline.jsonl 第 1 行的 verdict 是 '無法判斷'，不是 切題／離題"


def _drift_baseline_selected_not_bool(b, r, p):
    b[1]["selected"] = "yes"
    return "baseline.jsonl 第 2 行的 selected 是 'yes'，不是 true／false"


def _drift_baseline_duplicate(b, r, p):
    b.append(dict(b[0]))
    return f"baseline.jsonl 第 18 行跟前面的列重複：{WEEK_B} {_link(45)}"


def _drift_revision_unknown(b, r, p):
    r[0]["link"] = _link(99)
    return f"revisions.jsonl 第 1 行改判的文章不在基準裡：{WEEK_B} {_link(99)}"


def _drift_revision_from(b, r, p):
    r[0]["from"] = "離題"
    return "revisions.jsonl 第 1 行的 from 是 '離題'，基準那一列現在是 '切題'"


def _drift_revision_to(b, r, p):
    r[0]["to"] = "保留"
    return "revisions.jsonl 第 1 行的 to 是 '保留'，不是 切題／離題"


def _drift_database_missing(b, r, p):
    p[:] = [a for a in p if a["link"] != _link(29)]
    return f"資料庫找不到 1 個連結：\n  {_link(29)}"


def _drift_category(b, r, p):
    next(a for a in p if a["link"] == _link(30))["major_category"] = "號誌設備"
    return f"2026-11-02：1 篇不在重建的池裡（資料庫的類別不在 道安政策 與匯流的類別裡）：\n  {_link(30)}"


def _drift_score(b, r, p):
    next(a for a in p if a["link"] == _link(45))["initial_quality_score"] = 0.99
    return "2026-11-09：現行選材跟當時選進的不同（多 1、少 1）"


@pytest.mark.parametrize("drift", [
    _drift_baseline_bad_verdict, _drift_baseline_selected_not_bool, _drift_baseline_duplicate,
    _drift_revision_unknown, _drift_revision_from, _drift_revision_to,
    _drift_database_missing, _drift_category, _drift_score,
], ids=lambda f: f.__name__[7:])
def test_replay_input_drift_exits_2_before_any_judge_call(gem, monkeypatch, capsys, drift):
    b, r, p = _baseline(), _revisions(), _pool_rows()
    words = drift(b, r, p)
    code, out, err = _replay(gem, monkeypatch, capsys, baseline=b, revisions=r, pool=p)
    assert code == 2 and gem.prompts == [] and out == ""
    assert words in err


def test_replay_baseline_lines_that_are_not_json_objects_exit_2(gem, monkeypatch, capsys):
    lines = _jsonl(_baseline()).splitlines()
    code, out, err = _replay(gem, monkeypatch, capsys, baseline="\n".join([lines[0], "not json", "", "[1]", *lines[1:]]) + "\n")
    assert code == 2 and gem.prompts == [] and out == ""
    assert "baseline.jsonl 第 2 行不是 JSON 物件" in err and "baseline.jsonl 第 4 行不是 JSON 物件" in err


def test_replay_revision_lines_that_are_not_json_objects_exit_2(gem, monkeypatch, capsys):
    code, out, err = _replay(gem, monkeypatch, capsys, revisions="not json\n\n[1]\n" + _jsonl(_revisions()))
    assert code == 2 and gem.prompts == [] and out == ""
    assert "revisions.jsonl 第 1 行不是 JSON 物件" in err and "revisions.jsonl 第 3 行不是 JSON 物件" in err


@pytest.mark.parametrize("name, line, key", [
    *[("baseline", 4, k) for k in ("week", "run", "title", "link", "selected", "verdict")],
    *[("revisions", 1, k) for k in ("week", "link", "from", "to")],
], ids=str)
def test_replay_a_row_missing_any_required_field_exits_2_before_reading_the_database(gem, monkeypatch, capsys, name, line, key):
    """欄位清單用字面值寫：照腳本的常數參數化，常數少一個欄位時案例也跟著少一個。"""
    b, r = _baseline(), _revisions()
    del (b if name == "baseline" else r)[line - 1][key]
    code, out, err = _replay(gem, monkeypatch, capsys, baseline=b, revisions=r)
    assert code == 2 and gem.prompts == [] and gem.db.calls == [] and out == ""
    assert f"{name}.jsonl 第 {line} 行缺欄位：{key}" in err.splitlines()


@pytest.mark.parametrize("cfg, words", [
    (None, "本機設定的 category_digest 沒有 道安政策"),
    ({**CFG, "max_articles": 3}, "2026-11-02：現行選材跟當時選進的不同（多 0、少 1）"),
    ({**CFG, "max_articles": 5}, "2026-11-02：現行選材跟當時選進的不同（多 1、少 0）"),
    ({**CFG, "quality_floor": 0.62}, "2026-11-09：現行選材跟當時選進的不同（多 0、少 1）"),
    ({**CFG, "include_categories": []}, "2026-11-02：3 篇不在重建的池裡"),
], ids=["no-digest-config", "max-articles-lowered", "max-articles-raised", "floor-above-a-selected-article", "siblings-dropped"])
def test_replay_local_config_that_differs_from_then_exits_2(gem, monkeypatch, capsys, cfg, words):
    code, out, err = _replay(gem, monkeypatch, capsys, cfg=cfg)
    assert code == 2 and gem.prompts == [] and out == ""
    assert words in err


def test_replay_judges_the_pool_above_the_configured_quality_floor(gem, monkeypatch, capsys):
    """下限設 0.5（不是預設的 0.18，也不是其他案例的 0.4）：31（0.45）不送判；現行選材沒變，所以照跑。"""
    code, out, _ = _replay(gem, monkeypatch, capsys, cfg={**CFG, "quality_floor": 0.5})
    assert code == 0
    assert [_titles(p) for p in gem.prompts] == [[_title(n) for n in range(21, 31)], [_title(n) for n in range(41, 46)]]
    assert out.splitlines()[1:3] == [
        "套用設定：quality_floor=0.5 max_articles=4 include_categories=['科技執法']",
        "2026-11-02（run 111）：池 12 篇（只有標題 7）、有效池 10 篇；現行選材 4 篇跟當時選進的相同",
    ]


def test_replay_reads_the_pool_rows_read_only_in_batches_of_ten(gem, monkeypatch, capsys):
    _replay(gem, monkeypatch, capsys)
    calls = gem.db.calls
    assert {c[0] for c in calls} <= {"table", "select", "in_", "execute"}
    assert {c[1] for c in calls if c[0] == "table"} == {"articles"}
    assert {c[1] for c in calls if c[0] == "select"} == {POOL_COLUMNS}
    batches = [c[2] for c in calls if c[0] == "in_"]
    assert [len(b) for b in batches] == [10, 7]
    assert sorted(link for b in batches for link in b) == sorted(_link(n) for n, *_ in POOL)


def test_replay_never_prints_summary_text(gem, monkeypatch, capsys):
    _, out, err = _replay(gem, monkeypatch, capsys)
    assert _pool_line(24, "排除", "基準切題", "誤殺") in out.splitlines()
    for n, _, _, _, kind, *_ in POOL:
        if kind == "normal":
            assert _normal(n)[:20] not in out + err


def test_real_baseline_with_its_revisions_gives_the_recorded_weekly_counts():
    """evaluation.md「複核後的逐週彙總（T017）」的前兩欄：每週選進的離題、池裡的離題（套用改判之後）。"""
    rows, applied = m.load_baseline(m.BASELINE_FILE, m.REVISIONS_FILE)
    weeks = sorted({r["week"] for r in rows})
    assert (len(rows), applied) == (315, 24)
    assert weeks == ["2026-11-02", "2026-11-09", "2026-11-16", "2026-11-23", "2026-11-30", "2026-12-07", "2026-12-14"]
    assert [sum(r["week"] == w and r["selected"] and r["verdict"] == "離題" for r in rows) for w in weeks] == [4, 2, 5, 7, 11, 8, 12]
    assert [sum(r["week"] == w and r["verdict"] == "離題" for r in rows) for w in weeks] == [15, 7, 10, 10, 15, 10, 23]


def test_no_mode_exits_2_without_loading_env(gem, monkeypatch, capsys):
    monkeypatch.setattr(m, "load_env_and_analyzer", lambda: pytest.fail("沒給模式不該載 .env"))
    with pytest.raises(SystemExit) as e:
        m.main([])
    assert e.value.code == 2 and gem.db.calls == [] and gem.prompts == []


def test_replay_help_does_not_load_env_or_touch_the_database(gem, monkeypatch, capsys):
    monkeypatch.setattr(m, "load_env_and_analyzer", lambda: pytest.fail("--help 不該載 .env"))
    with pytest.raises(SystemExit) as e:
        m.main(["replay", "--help"])
    out = capsys.readouterr().out
    assert e.value.code == 0 and gem.db.calls == [] and gem.prompts == []
    assert "baseline.jsonl" in out and "--week" in out and "--check" in out
