"""`measure_digest_relevance.py`（spec 022 T025）：samples、replay、pool 三種模式都跑真的 main()、判斷、抓內文、解析與選材。
邊界只換資料庫、基準檔、pipeline 設定、requests.post（假回應照 prompt 裡的標題與步驟給判定）與媒體頁的 requests.Session。"""
import json
import logging
import os
import re
import subprocess
import sys
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch

import dotenv
import pytest
import requests

_REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
_SCRIPTS = os.path.join(_REPO, "scripts")
_SPEC_DIR = os.path.join(_REPO, "specs", "022-policy-digest-relevance")
sys.path.insert(0, _REPO)
sys.path.insert(0, _SCRIPTS)

import measure_digest_relevance as m  # noqa: E402
import src.pipeline_config as pipeline_config  # noqa: E402
import src.storage as storage  # noqa: E402
from src import analyzer, gn_resolver  # noqa: E402
from tests.unit.test_digest_inclusion_judge import BASES, VERDICTS, missing_and_unknown  # noqa: E402

with patch.object(dotenv, "load_dotenv", lambda *a, **k: False):  # 模組層會載 .env
    import replay_digest_pool  # noqa: E402

FAKE_KEY = "fake-not-a-real-key"
BASE = "gemini-3.8-flash"
MODEL_LINE = "收錄判斷的模型設定：模型尾段=flash（來源：GEMINI_MODEL_NAME）"
CALL_LINES = ["Gemini 呼叫用這條路徑自己的設定：模型尾段=flash，maxOutputTokens=65536，timeout=240 秒",
              "Gemini 用量：模型尾段=flash，輸入 900、輸出 120、思考 30 tokens，finishReason=STOP"]
CATEGORY = "道安政策"
CFG = {"quality_floor": 0.4, "max_articles": 4, "trigger_count": 2, "include_categories": ["科技執法"]}
WEEK_A, WEEK_B = "2026-11-02", "2026-11-09"
EMPTY_POOL = "有效池是空的，沒有文章可判"
RUNS = {WEEK_A: "111", WEEK_B: "222"}
POOL_COLUMNS = "link,title,source,major_category,initial_quality_score,summary"
SAME = object()

# 編號、週、類別、品質分數、資料庫的摘要（SAME 是跟標題一樣）、基準判定、當時有沒有選進、第一步、第二步、媒體頁
# 媒體頁：body 有內文、og 只有簡介、403 被擋（有摘要的退回摘要）；None 是第一步就決定、不該去抓。44 低於下限 0.4，不送判
POOL = [
    (21, WEEK_A, "道安政策", 0.95, "normal", "離題", True, "不收", None, None),
    (22, WEEK_A, "科技執法", 0.93, SAME, "離題", True, "有疑慮", "收", "body"),
    (23, WEEK_A, "道安政策", 0.91, SAME, "切題", True, "收", None, None),
    (24, WEEK_A, "道安政策", 0.89, "normal", "切題", True, "有疑慮", "有疑慮", "body"),
    (25, WEEK_A, "科技執法", 0.87, "normal", "離題", False, "收", None, None),
    (26, WEEK_A, "道安政策", 0.85, None, "離題", False, "有疑慮", "收", "body"),
    (27, WEEK_A, "道安政策", 0.83, "", "離題", False, "有疑慮", "收", "og"),
    (28, WEEK_A, "道安政策", 0.81, "normal", "切題", False, "有疑慮", "不收", "body"),
    (29, WEEK_A, "道安政策", 0.79, "", "離題", False, "有疑慮", "有疑慮", "403"),
    (30, WEEK_A, "科技執法", 0.77, "normal", "離題", False, "收", None, None),
    (31, WEEK_A, "道安政策", 0.75, "normal", "離題", False, "不收", None, None),
    (32, WEEK_A, "道安政策", 0.73, "normal", "切題", False, "不收", None, None),
    (33, WEEK_A, "道安政策", 0.71, SAME, "切題", False, "不收", None, None),
    (34, WEEK_A, "道安政策", 0.69, "normal", "切題", False, "有疑慮", "不收", "body"),
    (35, WEEK_A, "道安政策", 0.67, "normal", "切題", False, "有疑慮", "不收", "body"),
    (36, WEEK_A, "道安政策", 0.65, "normal", "離題", False, "有疑慮", "不收", "body"),
    (37, WEEK_A, "道安政策", 0.63, "normal", "切題", False, "有疑慮", "有疑慮", "body"),
    (38, WEEK_A, "道安政策", 0.61, "normal", "切題", False, "有疑慮", "有疑慮", "body"),
    (39, WEEK_A, "道安政策", 0.59, "normal", "切題", False, "有疑慮", "有疑慮", "body"),
    (40, WEEK_A, "道安政策", 0.57, "normal", "切題", False, "有疑慮", "有疑慮", "403"),
    (41, WEEK_A, "道安政策", 0.55, "normal", "離題", False, "有疑慮", "有疑慮", "403"),
    (42, WEEK_A, "道安政策", 0.53, "normal", "切題", False, "有疑慮", "有疑慮", "403"),
    (43, WEEK_A, "道安政策", 0.51, "normal", "切題", False, "有疑慮", "有疑慮", "403"),
    (44, WEEK_A, "道安政策", 0.30, "normal", "切題", False, None, None, None),
    (51, WEEK_B, "道安政策", 0.90, "normal", "切題", True, "收", None, None),
    (52, WEEK_B, "道安政策", 0.80, "normal", "切題", True, "有疑慮", "收", "body"),
    (53, WEEK_B, "科技執法", 0.70, SAME, "切題", True, "有疑慮", "有疑慮", "403"),
    (54, WEEK_B, "道安政策", 0.60, "normal", "離題", True, "不收", None, None),
    (55, WEEK_B, "道安政策", 0.50, "normal", "離題", False, "收", None, None),
]
ROW = {row[0]: row for row in POOL}

# 週 A 每篇的 (編號, 判定, 依據, 選進)：收、有疑慮、不收，各照分數由高到低；選進的是判收的前 4 篇
LISTED_A = [
    (22, "收", "內文", True), (23, "收", "標題", True), (25, "收", "標題", True), (26, "收", "內文", True),
    (27, "收", "簡介", False), (30, "收", "標題", False),
    (24, "有疑慮", "內文", False), (29, "有疑慮", "只有標題", False),
    *[(n, "有疑慮", "內文", False) for n in (37, 38, 39)], *[(n, "有疑慮", "簡介", False) for n in (40, 41, 42, 43)],
    (21, "不收", "標題", False), (28, "不收", "內文", False),
    *[(n, "不收", "標題", False) for n in (31, 32, 33)], *[(n, "不收", "內文", False) for n in (34, 35, 36)],
]
SELECTED_A = "選進 4 篇（判收 6 篇）"
COUNTS_A = "不收 8、有疑慮 9；依據：標題 7、內文 10、簡介 5、只有標題 1"
REPLAY_HEAD = [
    "基準 29 列、2 週，套用改判 1 列",
    "套用設定：quality_floor=0.4 max_articles=4 include_categories=['科技執法']",
    "2026-11-02（run 111）：池 24 篇（只有標題 6）、有效池 23 篇；現行選材 4 篇跟當時選進的相同",
    "2026-11-09（run 222）：池 5 篇（只有標題 1）、有效池 5 篇；現行選材 4 篇跟當時選進的相同",
]
SUMMARY_A = "2026-11-02｜選進 4（判收 6）｜選進的離題 3（當時 2）｜不收 8、有疑慮 9"
SUMMARY_B = "2026-11-09｜選進 3（判收 3）｜選進的離題 2（當時 2）｜不收 1、有疑慮 1"
NOT_RUN = "（照現行選材，這一次不算數）"

SAMPLE_TITLES = ["樣本一 食安會報 - 測試報", "樣本二 科技執法抓垃圾 - 測試報", "樣本三 機車修法 - 測試報"]


def _title(n):
    return f"測試文章{n:02d} 交通新聞 - 測試報"


def _link(n):
    return f"https://r.test/{n}"


def _source(n):
    return "甲報" if n % 2 else "乙報"


def _normal(n):
    return f"摘要內文{n:02d}：交通部公告新制，自下個月起調整機車考照規則，並說明申請流程與注意事項。"


def _summary_of(n):
    kind = ROW[n][4]
    return {"normal": _normal(n)}.get(kind, _title(n) if kind is SAME else kind)


def _calls_line(n):
    return f"生成式 AI 呼叫 {n} 次（HTTP 重試也算）"


# ── 假的邊界 ──────────────────────────────────────────────────────────────────

class _Resp:
    headers = {}
    text = ""

    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body


class _Page:
    headers = {"Content-Type": "text/html; charset=utf-8"}

    def __init__(self, page):
        self.status_code = page if isinstance(page, int) else 200
        self.text = "" if isinstance(page, int) else page
        self.content = self.text.encode("utf-8")

    def raise_for_status(self):
        if self.status_code != 200:
            raise requests.HTTPError(f"{self.status_code} 被擋", response=self)


def _page(n, kind):
    if kind == "body":
        return f"<article><p>頁面內文{n}：{'議員質疑號誌秒數太短，警察局說明設點的依據。' * 5}</p></article>"
    return f'<meta property="og:description" content="頁面簡介{n}">' if kind == "og" else 403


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
    def __init__(self):
        self.articles, self.calls = [], []

    def table(self, name):
        self.calls.append(("table", name))
        return _Query(self, self.articles if name == "articles" else [])


@pytest.fixture(autouse=True)
def gem(monkeypatch, tmp_path):
    """真的 .env 不載，資料庫、Gemini、媒體頁都不碰；first、second 是兩步照標題給的 (判定, 原因)，fail 裡的第幾次請求回 500。"""
    monkeypatch.setattr(m, "_ENV_FILE", str(tmp_path / "no-such.env"))
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    for name in ("GEMINI_MODEL_RELEVANCE", "GEMINI_RELEVANCE_MAX_OUTPUT_TOKENS", "GEMINI_MAX_OUTPUT_TOKENS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(analyzer, "GEMINI_MODEL", BASE)
    monkeypatch.setattr(analyzer, "_CALL_COUNTS", {"generative": 100, "embedding": 7})
    monkeypatch.setattr(analyzer.time, "sleep", lambda _s: None)
    g = SimpleNamespace(prompts=[], fail=set(), first={}, second={}, pages={}, fetched=[], db=_FakeDB(), tmp=tmp_path)

    def fake_post(url, **kwargs):
        g.prompts.append(kwargs["json"]["contents"][0]["parts"][0]["text"])
        if len(g.prompts) in g.fail:
            return _Resp(500, {})
        answers = g.first if g.prompts[-1].splitlines()[0].endswith("只給標題。") else g.second
        items = [{"id": i, "verdict": answers[t][0], "reason": answers[t][1]}
                 for i, t in enumerate(_titles(g.prompts[-1]), 1)]
        return _Resp(200, {
            "candidates": [{"content": {"parts": [{"text": json.dumps(items, ensure_ascii=False)}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 900, "candidatesTokenCount": 120, "thoughtsTokenCount": 30}})

    class Session:
        def get(self, url, **kwargs):
            g.fetched.append(url)
            return _Page(g.pages.get(url, 404))

    monkeypatch.setattr(analyzer.requests, "post", fake_post)
    monkeypatch.setattr(gn_resolver.requests, "Session", Session)
    monkeypatch.setattr(storage, "_get_client", lambda: g.db)
    return g


def _titles(prompt):
    return re.findall(r"^\[\d+\] 標題：(.*)$", prompt, re.M)


def _pool_rows():
    return [{"link": _link(n), "title": _title(n), "source": _source(n), "major_category": cat,
             "initial_quality_score": q, "summary": _summary_of(n)} for n, _, cat, q, *_ in POOL]


def _baseline():
    """檔案順序故意反過來（後面的週、低分的在前），重播要自己照週次與分數排。"""
    return [{"week": week, "run": RUNS[week], "title": _title(n), "link": _link(n), "selected": selected,
             "verdict": base, "reason": f"基準理由{n}", "basis": "摘要", "judged_by": "agent", "reviewed": False}
            for n, week, _, _, _, base, selected, *_ in reversed(POOL)]


def _revision(n, old, new):
    return {"week": ROW[n][1], "title": _title(n), "link": _link(n), "from": old, "to": new,
            "reason": "改判理由", "decided": "2026-12-14"}


def _revisions():
    return [_revision(51, "切題", "離題")]


def _jsonl(rows):
    return rows if isinstance(rows, str) else "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def _set_up(g, monkeypatch, pool=None, cfg=CFG, first=None, second=None):
    """資料庫、設定、媒體頁與兩步的回答照 POOL；first、second 蓋掉個別標題的回答。"""
    g.db.articles[:] = _pool_rows() if pool is None else pool
    for n, *_, step1, step2, page in POOL:
        g.first[_title(n)], g.second[_title(n)] = (step1, f"標題理由{n:02d}"), (step2, f"內文理由{n:02d}")
        g.pages[_link(n)] = _page(n, page)
    g.first.update(first or {})
    g.second.update(second or {})
    monkeypatch.setattr(pipeline_config, "load_pipeline_config",
                        lambda *a, **k: {"category_digest": {CATEGORY: cfg} if cfg else {}})


def _main(capsys, *argv):
    code = m.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def _replay(g, monkeypatch, capsys, *argv, baseline=None, revisions=None, **setup):
    for name, attr, rows in (("baseline.jsonl", "BASELINE_FILE", _baseline() if baseline is None else baseline),
                             ("revisions.jsonl", "REVISIONS_FILE", _revisions() if revisions is None else revisions)):
        (g.tmp / name).write_text(_jsonl(rows), encoding="utf-8")
        monkeypatch.setattr(m, attr, str(g.tmp / name))
    _set_up(g, monkeypatch, **setup)
    return _main(capsys, "replay", *argv)


def _pool_file_rows(week=WEEK_A):
    """正式產生池檔的那個函式寫的列：連結照字母排，跟分數的順序不同。"""
    return replay_digest_pool.pool_records([r for r, row in zip(_pool_rows(), POOL) if row[1] == week], week, RUNS[week], set())


def _pool(g, monkeypatch, capsys, rows=None, **setup):
    path = g.tmp / "pool.jsonl"
    path.write_text(_jsonl(_pool_file_rows() if rows is None else rows), encoding="utf-8")
    monkeypatch.setattr(m, "BASELINE_FILE", str(g.tmp / "no-baseline.jsonl"))
    monkeypatch.setattr(m, "REVISIONS_FILE", str(g.tmp / "no-revisions.jsonl"))
    _set_up(g, monkeypatch, **setup)
    return _main(capsys, "pool", str(path))


def _samples(g, monkeypatch, capsys, first=None, second=None, rows=None):
    """第一篇看標題就判不收，第二篇看內文、第三篇看摘要（媒體頁沒有內文）。資料庫回的順序跟 SAMPLES 相反。"""
    first = {0: "不收", 1: "有疑慮", 2: "有疑慮", **(first or {})}
    second = {1: "不收", 2: "收", **(second or {})}
    g.first = {t: (first[i], f"樣本標題理由{i + 1}") for i, t in enumerate(SAMPLE_TITLES)}
    g.second = {SAMPLE_TITLES[i]: (v, f"樣本內文理由{i + 1}") for i, v in second.items()}
    links = [s[0] for s in m.SAMPLES]
    g.pages = {links[1]: _page(1, "body"), links[2]: 403}
    g.db.articles[:] = rows if rows is not None else [
        {"link": link, "title": title, "source": "測試報", "summary": _normal(70 + i)}
        for i, (link, title) in reversed(list(enumerate(zip(links, SAMPLE_TITLES))))]
    return _main(capsys, "samples")


def _section(out, head):
    lines = out.splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith(head))
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith(("===", "生成式 AI 呼叫"))), len(lines))
    return lines[start], lines[start + 1:end]


def _judged(out, head):
    """這一段裡「判斷有執行」之後的行（前面是判斷自己的 log）。"""
    lines = _section(out, head)[1]
    return lines[lines.index("判斷有執行") + 1:]


def _line(n, verdict, basis, *marks):
    reason = f"{'標題' if basis == '標題' else '內文'}理由{n:02d}"
    return "｜".join([ROW[n][1], verdict, _title(n), _source(n), f"判斷原因：{reason}", f"依據：{basis}", *marks, _link(n)])


# ── 列舉的值、樣本 ────────────────────────────────────────────────────────────

def test_listed_verdicts_and_bases_cover_the_contract():
    """判定照這個順序分組印、依據照這個順序數：少一種，那一種的文章就不印、不算，篇數不會報錯。"""
    assert sorted(m.LISTED_ORDER) == sorted(VERDICTS)
    assert m.LISTED_ORDER == ("收", "有疑慮", "不收")
    assert list(m.BASES) == BASES


def test_samples_are_the_three_fr010_articles():
    assert m.SAMPLES == (
        ("https://news.google.com/rss/articles/CBMib0FVX3lxTE5GaXVJMzZrbzRHS3NFQzVHM3Rsb0ljdC1KSHNwc1BDMm9XUEhJTC1EWHNDTkF6bFpjcVBKcllVTGctWWNOZ1A0U0YzdHE0WDRBVkV1d2ozMEJBXzYyN2tSN0NrRDZMWDZRVlVTVThDcw?oc=5",
         "07-27 食安會報", True),
        ("https://n.yam.com/Article/20261026249515", "11-05 嘉義科技執法抓垃圾", True),
        ("https://www.storm.mg/lifestyle/11148634", "08-31 駕艙機車修法稿", False),
    )
    with open(os.path.join(_SPEC_DIR, "tasks.md"), encoding="utf-8") as f:
        tasks = f.read()
    for link, _, _ in m.SAMPLES:
        assert f"`{link}`" in tasks


def test_samples_are_judged_together_and_printed_with_what_each_needs(gem, monkeypatch, capsys):
    code, out, err = _samples(gem, monkeypatch, capsys)
    assert (code, err) == (0, "")
    assert [_titles(p) for p in gem.prompts] == [SAMPLE_TITLES, SAMPLE_TITLES[1:]]
    assert gem.prompts[0].startswith("以下是「道安政策」彙整的候選報導，共 3 篇")
    head, lines = _section(out, "=== 樣本")
    assert head == out.splitlines()[0] == "=== 樣本（FR-010）==="
    assert lines[-4:] == [
        f"07-27 食安會報｜{SAMPLE_TITLES[0]}｜判定 不收｜依據：標題｜判斷原因：樣本標題理由1｜相符",
        f"11-05 嘉義科技執法抓垃圾｜{SAMPLE_TITLES[1]}｜判定 不收｜依據：內文｜判斷原因：樣本內文理由2｜相符",
        f"08-31 駕艙機車修法稿｜{SAMPLE_TITLES[2]}｜判定 收｜依據：簡介｜判斷原因：樣本內文理由3｜原因要人看：不能以離題為由判不收",
        "離題樣本相符 2/2",
    ]
    assert out.splitlines()[-1] == _calls_line(2)


@pytest.mark.parametrize("first, second, endings", [
    ({}, {1: "有疑慮"}, ["｜相符", "｜不符", "離題樣本相符 1/2"]),
    ({}, {1: "收"}, ["｜相符", "｜不符", "離題樣本相符 1/2"]),
    ({0: "收"}, {}, ["｜不符", "｜相符", "離題樣本相符 1/2"]),
    ({0: "收"}, {1: "有疑慮"}, ["｜不符", "｜不符", "離題樣本相符 0/2"]),
], ids=["second-in-doubt", "second-included", "first-included", "neither"])
def test_only_an_excluded_off_topic_sample_matches(gem, monkeypatch, capsys, first, second, endings):
    _, out, _ = _samples(gem, monkeypatch, capsys, first=first, second=second)
    lines = _section(out, "=== 樣本")[1][-4:]
    assert [line[-len(end):] for line, end in zip([lines[0], lines[1], lines[3]], endings)] == endings


@pytest.mark.parametrize("verdict", ["收", "不收", "有疑慮"])
def test_third_sample_is_left_to_a_reader_whatever_the_verdict(gem, monkeypatch, capsys, verdict):
    _, out, _ = _samples(gem, monkeypatch, capsys, second={2: verdict})
    line, matched = _section(out, "=== 樣本")[1][-2:]
    assert f"｜判定 {verdict}｜" in line and line.endswith("｜原因要人看：不能以離題為由判不收")
    assert matched == "離題樣本相符 2/2", "第三篇不算進相符的篇數"


def test_samples_that_were_not_judged_say_so_without_any_verdict(gem, monkeypatch, capsys):
    gem.fail = {1, 2}
    code, out, _ = _samples(gem, monkeypatch, capsys)
    assert code == 0
    assert out.splitlines()[-2:] == ["樣本判斷沒有執行：第一步：呼叫失敗", _calls_line(2)]
    assert "相符" not in out and "判定" not in out


def test_missing_sample_exits_2_before_any_judge_call(gem, monkeypatch, capsys):
    rows = [{"link": link, "title": "標題", "source": "測試報", "summary": ""} for link, _, _ in m.SAMPLES[::2]]
    code, out, err = _samples(gem, monkeypatch, capsys, rows=rows)
    assert (code, out, gem.prompts) == (2, "", [])
    assert f"[量測] 資料庫找不到 1 個連結：\n  {m.SAMPLES[1][0]}" in err


# ── 重播 ──────────────────────────────────────────────────────────────────────

def test_fixture_preconditions():
    only = [n for n in ROW if analyzer._is_title_only_article({"title": _title(n), "summary": _summary_of(n)})]
    assert only == [22, 23, 26, 27, 29, 33, 53]
    counts = Counter(verdict for _, verdict, _, _ in LISTED_A), Counter(basis for _, _, basis, _ in LISTED_A)
    off = sum(ROW[n][5] == "離題" for n, *_, chosen in LISTED_A if chosen)
    then = sum(row[1] == WEEK_A and row[6] and row[5] == "離題" for row in POOL)
    numbers = [sum(chosen for *_, chosen in LISTED_A), *counts[0].values(), *counts[1].values(), off, then]
    assert len(numbers) == len(set(numbers)) == 10 and 0 not in numbers, "兩行裡的十個數字各不相同，對調任何兩個都會紅"
    assert [ROW[n][5] for n, verdict, _, chosen in LISTED_A if verdict == "收" and not chosen] == ["離題", "離題"]


def test_replay_judges_each_weeks_effective_pool_once_in_quality_order(gem, monkeypatch, capsys):
    """基準檔的順序是反的；送判的是有效池（低於下限的 44 不送），照分數由高到低，週次由早到晚；只抓第一步有疑慮的。"""
    code, _, _ = _replay(gem, monkeypatch, capsys)
    assert code == 0
    doubtful = [n for n, *_, step1, _, _ in POOL if step1 == "有疑慮"]
    assert [_titles(p) for p in gem.prompts] == [
        [_title(n) for n in range(21, 44)], [_title(n) for n in doubtful if n < 50],
        [_title(n) for n in range(51, 56)], [_title(52), _title(53)]]
    assert all(p.startswith("以下是「道安政策」彙整的候選報導") for p in gem.prompts)
    assert gem.fetched == [_link(n) for n in doubtful]


def test_replay_prints_the_baseline_the_config_and_each_weeks_pool_first(gem, monkeypatch, capsys):
    _, out, _ = _replay(gem, monkeypatch, capsys)
    assert out.splitlines()[:6] == REPLAY_HEAD + ["重播 2 週，每週判一次（每次最多 4 次生成式 AI 呼叫）", "=== 2026-11-02（run 111）==="]


def test_title_only_count_in_the_head_covers_the_whole_pool(gem, monkeypatch, capsys):
    """低於品質下限的 44 也只有標題時照算：這個數字講的是整個池，不是有效池。"""
    pool = _pool_rows()
    pool[[row[0] for row in POOL].index(44)]["summary"] = _title(44)
    _, out, _ = _replay(gem, monkeypatch, capsys, pool=pool)
    assert out.splitlines()[2].startswith("2026-11-02（run 111）：池 24 篇（只有標題 7）、有效池 23 篇；")


def test_replay_week_with_nothing_above_the_floor_was_not_judged(gem, monkeypatch, capsys):
    baseline = [{**r, "selected": False} for r in _baseline()]
    code, out, _ = _replay(gem, monkeypatch, capsys, baseline=baseline, cfg={**CFG, "quality_floor": 0.99})
    assert code == 0 and gem.prompts == []
    assert out.count(f"判斷沒有執行：{EMPTY_POOL}{NOT_RUN}") == 2 and "判斷有執行 0/2 週" in out
    assert out.splitlines()[-1] == _calls_line(0)


def test_replay_counts_the_week_and_lists_every_judged_article(gem, monkeypatch, capsys):
    """離題的 27、30 判收，但排在前 4 篇之外：不算選進，也不算選進的離題。選進的離題 3、當時 2，多一篇就是變多。"""
    _, out, _ = _replay(gem, monkeypatch, capsys)
    marks = {n: [f"基準{ROW[n][5]}", *(["選進"] if chosen else []),
                 *(["選進的離題"] if chosen and ROW[n][5] == "離題" else [])] for n, _, _, chosen in LISTED_A}
    assert _judged(out, f"=== {WEEK_A}") == [
        f"{SELECTED_A}：離題 3（當時選進的離題 2），變多", COUNTS_A,
        *[_line(n, verdict, basis, *marks[n]) for n, verdict, basis, _ in LISTED_A]]
    assert _line(22, "收", "內文", "基準離題", "選進", "選進的離題") in out.splitlines()
    assert _line(23, "收", "標題", "基準切題", "選進") in out.splitlines()
    assert _line(30, "收", "標題", "基準離題") in out.splitlines()


def test_replay_section_starts_with_the_logs_of_the_judge_and_of_the_page_fetching(gem, monkeypatch, capsys):
    """整段逐行：兩支模組的 log 照發生的順序夾在標頭與「判斷有執行」之間。離題 2、當時也是 2：沒有變多。"""
    _, out, _ = _replay(gem, monkeypatch, capsys)
    assert _section(out, f"=== {WEEK_B}") == ("=== 2026-11-09（run 222）===", [
        MODEL_LINE, *CALL_LINES,
        "收錄判斷第一步（只看標題）：5 篇，收 2、不收 1、有疑慮 2",
        "抓內文失敗：domain=r.test status=403：403 被擋",
        "抓內文：2 篇，讀到內文 1、頁面沒有內文 0、失敗 1、沒去抓 0",
        *CALL_LINES,
        "收錄判斷第二步（附內文）：2 篇（內文 1、簡介 0、只有標題 1），收 1、不收 0、有疑慮 1",
        "判斷有執行",
        "選進 3 篇（判收 3 篇）：離題 2（當時選進的離題 2），沒有變多",
        "不收 1、有疑慮 1；依據：標題 3、內文 1、簡介 0、只有標題 1",
        _line(51, "收", "標題", "基準離題", "選進", "選進的離題"),
        _line(52, "收", "內文", "基準切題", "選進"),
        _line(55, "收", "標題", "基準離題", "選進", "選進的離題"),
        _line(53, "有疑慮", "只有標題", "基準切題"),
        _line(54, "不收", "標題", "基準離題"),
    ])


def test_usage_line_in_that_section_is_the_contract_one():
    assert missing_and_unknown("src/analyzer.py` 的 `_call_gemini", CALL_LINES[1:]) == ([], [])
    assert missing_and_unknown("src/analyzer.py` 的 `_call_gemini", [CALL_LINES[1].replace("思考", "推理")])[1] != []


@pytest.mark.parametrize("revisions, first, line", [
    ([], None, "選進 3 篇（判收 3 篇）：離題 1（當時選進的離題 1），沒有變多"),
    ([_revision(51, "切題", "離題"), _revision(54, "離題", "切題")], None,
     "選進 3 篇（判收 3 篇）：離題 2（當時選進的離題 1），變多"),
    (None, {_title(51): ("不收", "標題理由51")}, "選進 2 篇（判收 2 篇）：離題 1（當時選進的離題 2），沒有變多"),
], ids=["no-revision", "two-revisions-one-more", "one-fewer"])
def test_replay_compares_with_the_selection_of_that_week_after_the_revisions(gem, monkeypatch, capsys, revisions, first, line):
    _, out, _ = _replay(gem, monkeypatch, capsys, revisions=revisions, first=first)
    assert _judged(out, f"=== {WEEK_B}")[0] == line
    applied = 1 if revisions is None else len(revisions)
    assert out.splitlines()[0] == f"基準 29 列、2 週，套用改判 {applied} 列"


def test_replay_summary_has_one_line_per_week_then_the_call_count(gem, monkeypatch, capsys):
    code, out, _ = _replay(gem, monkeypatch, capsys)
    assert code == 0 and out.splitlines()[-5:] == [
        "=== 重播彙總 ===", "判斷有執行 2/2 週", SUMMARY_A, SUMMARY_B, _calls_line(4)]


def _fail_http(gem, monkeypatch):
    gem.fail = {3, 4}
    return "第一步：呼叫失敗", {}


def _fail_contract(gem, monkeypatch):
    return '第一步：判定值不合：id 4 是 "不確定"（重送 1 次後仍不合）', {_title(54): ("不確定", "判定值不合契約")}


def _judge_wrapper(monkeypatch, on_week_b):
    real = analyzer.judge_digest_inclusion
    monkeypatch.setattr(analyzer, "judge_digest_inclusion", lambda articles, label: (
        on_week_b(real, articles, label) if articles[0]["link"] == _link(51) else real(articles, label)))


def _fail_raise(gem, monkeypatch):
    def boom(real, articles, label):
        raise RuntimeError("boom")

    _judge_wrapper(monkeypatch, boom)
    return "呼叫失敗：RuntimeError", {}


def _fail_misaligned(gem, monkeypatch):
    _judge_wrapper(monkeypatch, lambda real, articles, label: (real(articles, label)[0][::-1], ""))
    return f"ValueError: 收錄判定對不上有效池：effective[0] 是 {_link(51)}，verdicts[0] 是 {_link(55)}", {}


@pytest.mark.parametrize("fail, calls", [(_fail_http, 4), (_fail_contract, 4), (_fail_raise, 2), (_fail_misaligned, 4)],
                         ids=["http-500", "bad-verdict-value", "judge-raises", "verdicts-misaligned"])
def test_replay_week_whose_judgment_did_not_run_is_marked_and_not_counted(gem, monkeypatch, capsys, fail, calls):
    """第二週的判斷沒有執行：那一週不印篇數，彙總標成不算數、給重跑的參數；第一週照算，exit 0。"""
    reason, first = fail(gem, monkeypatch)
    code, out, _ = _replay(gem, monkeypatch, capsys, first=first)
    assert code == 0
    week_b = _section(out, f"=== {WEEK_B}")[1]
    assert week_b[-1] == f"判斷沒有執行：{reason}{NOT_RUN}"
    assert not [line for line in week_b if line.startswith(("判斷有執行", "選進", "不收", WEEK_B))]
    assert out.splitlines()[-6:] == [
        "=== 重播彙總 ===", "判斷有執行 1/2 週", SUMMARY_A, f"{WEEK_B}｜判斷沒有執行，不算數：{reason}",
        f"沒有執行的週要重跑：replay --week {WEEK_B}", _calls_line(calls)]


def test_replay_week_option_runs_only_those_weeks(gem, monkeypatch, capsys):
    code, out, _ = _replay(gem, monkeypatch, capsys, "--week", WEEK_B)
    assert code == 0 and _titles(gem.prompts[0]) == [_title(n) for n in range(51, 56)] and len(gem.prompts) == 2
    assert out.splitlines()[:4] == REPLAY_HEAD[:2] + REPLAY_HEAD[3:] + ["重播 1 週，每週判一次（每次最多 4 次生成式 AI 呼叫）"]
    assert _section(out, "=== 重播彙總")[1] == ["判斷有執行 1/1 週", SUMMARY_B]
    assert [c[2] for c in gem.db.calls if c[0] == "in_"] == [[_link(n) for n in (55, 54, 53, 52, 51)]]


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
    return f"baseline.jsonl 第 30 行跟前面的列重複：{WEEK_B} {_link(55)}"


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
    next(a for a in p if a["link"] == _link(55))["initial_quality_score"] = 0.99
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
    """下限設 0.52（不是預設的 0.18，也不是其他案例的 0.4）：43、55 不送判；現行選材沒變，所以照跑。"""
    code, out, _ = _replay(gem, monkeypatch, capsys, cfg={**CFG, "quality_floor": 0.52})
    assert code == 0
    assert [_titles(p) for p in gem.prompts[::2]] == [[_title(n) for n in range(21, 43)], [_title(n) for n in range(51, 55)]]
    assert out.splitlines()[1:3] == [
        "套用設定：quality_floor=0.52 max_articles=4 include_categories=['科技執法']",
        "2026-11-02（run 111）：池 24 篇（只有標題 6）、有效池 22 篇；現行選材 4 篇跟當時選進的相同",
    ]


# ── 一份池（盲測用）───────────────────────────────────────────────────────────

def test_pool_judges_the_file_once_and_prints_the_counts_and_every_article(gem, monkeypatch, capsys):
    """池檔是 replay_digest_pool.py --list 寫的那種；基準檔指到不存在的路徑，讀了就會丟錯。"""
    code, out, err = _pool(gem, monkeypatch, capsys)
    assert (code, err, len(gem.prompts)) == (0, "", 2)
    assert _titles(gem.prompts[0]) == [_title(n) for n in range(21, 44)], "照分數排，不是檔案的順序"
    assert out.splitlines()[:2] == ["=== 2026-11-02 的池：24 篇，有效池 23 篇 ===", MODEL_LINE]
    assert _judged(out, "=== 2026-11-02 的池") == [
        SELECTED_A, COUNTS_A,
        *[_line(n, verdict, basis, *(["選進"] if chosen else [])) for n, verdict, basis, chosen in LISTED_A]]
    assert out.splitlines()[-1] == _calls_line(2)
    assert "基準" not in out and "離題" not in out


def test_pool_uses_the_local_floor_and_max(gem, monkeypatch, capsys):
    _, out, _ = _pool(gem, monkeypatch, capsys, cfg={**CFG, "quality_floor": 0.52, "max_articles": 5})
    assert out.splitlines()[0] == "=== 2026-11-02 的池：24 篇，有效池 22 篇 ==="
    assert _judged(out, "=== 2026-11-02 的池")[0] == "選進 5 篇（判收 6 篇）"


def test_pool_that_was_not_judged_says_so_without_any_count(gem, monkeypatch, capsys):
    gem.fail = {1, 2}
    code, out, _ = _pool(gem, monkeypatch, capsys)
    assert code == 0
    assert out.splitlines()[-2:] == [f"判斷沒有執行：第一步：呼叫失敗{NOT_RUN}", _calls_line(2)]
    assert "選進" not in out and WEEK_A + "｜" not in out


def test_pool_with_nothing_above_the_floor_was_not_judged(gem, monkeypatch, capsys):
    code, out, _ = _pool(gem, monkeypatch, capsys, cfg={**CFG, "quality_floor": 0.99})
    assert code == 0 and gem.prompts == []
    assert out.splitlines() == ["=== 2026-11-02 的池：24 篇，有效池 0 篇 ===", f"判斷沒有執行：{EMPTY_POOL}{NOT_RUN}", _calls_line(0)]


def _bad_two_weeks(rows):
    rows[3]["week"] = WEEK_B
    return "pool.jsonl 有不只一週：2026-11-02、2026-11-09"


def _bad_duplicate(rows):
    rows.append(dict(rows[2]))
    return f"pool.jsonl 第 25 行跟前面的列重複：{_link(23)}"


def _bad_empty(rows):
    rows.clear()
    return "pool.jsonl 是空的"


def _bad_missing_week(rows):
    del rows[4]["week"]
    return "pool.jsonl 第 5 行缺欄位或不是文字：week"


def _bad_missing_link(rows):
    del rows[4]["link"]
    return "pool.jsonl 第 5 行缺欄位或不是文字：link"


def _bad_not_text(rows):
    rows[4].update(week=None, link=["https://r.test/25"])
    return "pool.jsonl 第 5 行缺欄位或不是文字：week、link"


@pytest.mark.parametrize("spoil", [_bad_two_weeks, _bad_duplicate, _bad_empty, _bad_missing_week, _bad_missing_link, _bad_not_text],
                         ids=lambda f: f.__name__[5:])
def test_bad_pool_file_exits_2_before_reading_the_database(gem, monkeypatch, capsys, spoil):
    rows = _pool_file_rows()
    words = spoil(rows)
    code, out, err = _pool(gem, monkeypatch, capsys, rows=rows)
    assert (code, out, gem.prompts, gem.db.calls) == (2, "", [], [])
    assert words in err and err.startswith("[量測] ")


def test_pool_lines_that_are_not_json_objects_exit_2_and_blank_lines_do_not(gem, monkeypatch, capsys):
    lines = _jsonl(_pool_file_rows()).splitlines()
    code, out, err = _pool(gem, monkeypatch, capsys, rows="\n".join([lines[0], "", "not json", "[1]", *lines[1:]]) + "\n")
    assert (code, out, gem.prompts) == (2, "", [])
    assert "pool.jsonl 第 3 行不是 JSON 物件" in err and "pool.jsonl 第 4 行不是 JSON 物件" in err
    _, _, err = _pool(gem, monkeypatch, capsys, rows="not json\n")
    assert "pool.jsonl 第 1 行不是 JSON 物件" in err and "是空的" not in err
    code, out, _ = _pool(gem, monkeypatch, capsys, rows="\n\n".join(lines) + "\n\n")
    assert code == 0 and out.startswith("=== 2026-11-02 的池：24 篇")


@pytest.mark.parametrize("raw", [
    _jsonl([{"week": "2026-11-02", "link": "https://r.test/21"}] * 2).encode("utf-16"),
    b"[" * 100_000 + b"]" * 100_000,
    b'{"week": "2026-11-02", "link": "https://r.test/21", "title": "\xff"}\n',
], ids=["utf-16", "deeply-nested", "one-bad-byte"])
def test_unreadable_pool_file_exits_2_instead_of_a_traceback(gem, monkeypatch, capsys, raw):
    path = gem.tmp / "pool.jsonl"
    path.write_bytes(raw)
    code, out, err = _main(capsys, "pool", str(path))
    assert (code, out, gem.prompts, gem.db.calls) == (2, "", [], [])
    assert "pool.jsonl 第 1 行不是 JSON 物件" in err


def test_pool_link_that_is_not_in_the_database_exits_2_before_any_judge_call(gem, monkeypatch, capsys):
    rows = _pool_file_rows() + [{"week": WEEK_A, "link": _link(99)}]
    code, out, err = _pool(gem, monkeypatch, capsys, rows=rows)
    assert (code, out, gem.prompts) == (2, "", [])
    assert f"資料庫找不到 1 個連結：\n  {_link(99)}" in err


def test_pool_file_that_does_not_exist_or_missing_config_exits_2(gem, monkeypatch, capsys):
    code, out, err = _main(capsys, "pool", str(gem.tmp / "no-such.jsonl"))
    assert (code, out, gem.db.calls) == (2, "", []) and "no-such.jsonl" in err
    code, out, err = _pool(gem, monkeypatch, capsys, cfg=None)
    assert (code, out, gem.prompts) == (2, "", []) and "本機設定的 category_digest 沒有 道安政策" in err


# ── 三種模式共用 ──────────────────────────────────────────────────────────────

RUNNERS = {"samples": _samples, "replay": _replay, "pool": _pool}


@pytest.mark.parametrize("mode, calls", [("samples", 2), ("replay", 4), ("pool", 2)])
def test_last_line_counts_the_calls_of_this_run_only(gem, monkeypatch, capsys, mode, calls):
    """計數器一開始是 100：印累計的會是 102 以上；第二次跑也只算那一次的。"""
    for _ in range(2):
        code, out, _ = RUNNERS[mode](gem, monkeypatch, capsys)
        assert code == 0 and out.splitlines()[-1] == _calls_line(calls)
        assert out.count("（HTTP 重試也算）") == 1


def test_http_retries_are_counted(gem, monkeypatch, capsys):
    gem.fail = {3}
    _, out, _ = _replay(gem, monkeypatch, capsys)
    assert "判斷有執行 2/2 週" in out and out.splitlines()[-1] == _calls_line(5)


@pytest.mark.parametrize("mode, batches", [("samples", [3]), ("replay", [10, 10, 9]), ("pool", [10, 10, 4])])
def test_database_reads_are_read_only_and_in_batches_of_ten(gem, monkeypatch, capsys, mode, batches):
    RUNNERS[mode](gem, monkeypatch, capsys)
    calls = gem.db.calls
    assert {c[0] for c in calls} == {"table", "select", "in_", "execute"}
    assert {c[1] for c in calls if c[0] == "table"} == {"articles"}
    assert {c[1] for c in calls if c[0] == "select"} == {POOL_COLUMNS}
    read = [c[2] for c in calls if c[0] == "in_"]
    assert [len(b) for b in read] == batches
    links = [link for b in read for link in b]
    assert len(set(links)) == len(links) and set(links) <= {a["link"] for a in gem.db.articles}


@pytest.mark.parametrize("mode", RUNNERS)
def test_summaries_and_bodies_are_never_printed(gem, monkeypatch, capsys, mode):
    _, out, err = RUNNERS[mode](gem, monkeypatch, capsys)
    assert "頁面內文" in gem.prompts[1] and "摘要內文" in gem.prompts[1], "判斷讀得到，輸出裡不能有"
    for text in ("摘要內文", "頁面內文", "頁面簡介", "議員質疑"):
        assert text not in out + err


def test_only_the_judge_and_the_page_loggers_reach_stdout(gem, monkeypatch, capsys):
    """資料庫 client 與 httpx 的 INFO 行帶資料庫網址與文章連結，不能跟著印進留下來的輸出。"""
    def client():
        logging.getLogger(storage.__name__).info("Supabase client 初始化成功：https://db.test")
        logging.getLogger("httpx").info("HTTP Request: GET https://db.test/rest/v1/articles")
        return gem.db

    monkeypatch.setattr(storage, "_get_client", client)
    code, out, _ = _replay(gem, monkeypatch, capsys)
    lines = out.splitlines()
    assert code == 0 and lines.count(MODEL_LINE) == 2 and sum(line.startswith("抓內文：") for line in lines) == 2
    assert "https://db.test" not in out


@pytest.mark.parametrize("name", ["src.analyzer", "src.gn_resolver"])
@pytest.mark.parametrize("argv", [("replay",), ("replay", "--check"), ("replay", "--week", "2026-01-05")],
                         ids=["judged", "check", "bad-input"])
def test_log_handler_and_level_do_not_outlive_the_run(gem, monkeypatch, capsys, name, argv):
    log = logging.getLogger(name)
    monkeypatch.setattr(log, "level", logging.ERROR)
    before = list(log.handlers)
    for _ in range(2):
        _, out, _ = _replay(gem, monkeypatch, capsys, *argv[1:])
        assert (log.handlers, log.level) == (before, logging.ERROR)
        assert out.splitlines().count(MODEL_LINE) == (2 if argv == ("replay",) else 0), "留著的話第二次會印兩遍"


# ── 載入順序與 --help ─────────────────────────────────────────────────────────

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


@pytest.mark.parametrize("mode", RUNNERS)
def test_main_loads_env_and_analyzer_before_reading_anything(gem, monkeypatch, capsys, mode):
    order = []
    real = m.load_env_and_analyzer
    monkeypatch.setattr(m, "load_env_and_analyzer", lambda: order.append("env") or real())
    monkeypatch.setattr(storage, "_get_client", lambda: order.append("db") or gem.db)
    code, _, _ = RUNNERS[mode](gem, monkeypatch, capsys)
    assert code == 0 and order == ["env", "db"]


@pytest.mark.parametrize("argv", [[], ["rulings"], ["pool"]], ids=["no-mode", "the-removed-mode", "pool-without-a-file"])
def test_bad_arguments_exit_2_without_loading_env(gem, monkeypatch, capsys, argv):
    monkeypatch.setattr(m, "load_env_and_analyzer", lambda: pytest.fail("參數不對不該載 .env"))
    with pytest.raises(SystemExit) as e:
        m.main(argv)
    assert e.value.code == 2 and gem.db.calls == [] and gem.prompts == []


@pytest.mark.parametrize("mode, words", [
    ("samples", ["FR-010", "最多 4 次"]),
    ("replay", ["baseline.jsonl", "baseline-revisions.jsonl", "--week", "--check", "每週最多 4 次"]),
    ("pool", ["scripts/replay_digest_pool.py <RUN_ID> --list --week", "最多 4 次"]),
])
def test_help_names_the_input_and_the_most_calls_without_loading_env(gem, monkeypatch, capsys, mode, words):
    monkeypatch.setattr(m, "load_env_and_analyzer", lambda: pytest.fail("--help 不該載 .env"))
    with pytest.raises(SystemExit) as e:
        m.main([mode, "--help"])
    out = capsys.readouterr().out
    assert e.value.code == 0 and gem.db.calls == [] and gem.prompts == []
    assert [w for w in words if w not in out] == []


# ── 真的基準檔與收錄價值的紀錄 ────────────────────────────────────────────────

def _spec_rows(name):
    return [row for _, row in m.json_lines(os.path.join(_SPEC_DIR, name))]


def test_real_baseline_with_its_revisions_gives_the_recorded_weekly_counts():
    """evaluation.md「收錄價值分開記之後的基準」的兩列：每週當時選進的離題、整個池的離題（套用改判之後）。"""
    rows, applied = m.load_baseline(m.BASELINE_FILE, m.REVISIONS_FILE)
    weeks = sorted({r["week"] for r in rows})
    assert (len(rows), applied) == (315, 6)
    assert weeks == ["2026-11-02", "2026-11-09", "2026-11-16", "2026-11-23", "2026-11-30", "2026-12-07", "2026-12-14"]
    assert [sum(r["week"] == w and r["selected"] and r["verdict"] == "離題" for r in rows) for w in weeks] == [4, 2, 5, 7, 4, 6, 6]
    assert [sum(r["week"] == w and r["verdict"] == "離題" for r in rows) for w in weeks] == [15, 7, 10, 10, 7, 8, 15]


def _documented_ruling_fields():
    """data-model.md「收錄價值的紀錄」那張表：欄位 → 說明格裡用反引號寫的值。"""
    with open(os.path.join(_SPEC_DIR, "data-model.md"), encoding="utf-8") as f:
        section = f.read().split("\n## 收錄價值的紀錄", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| (`[^|]+) \| (.+) \|$", section, re.M)
    return {name: re.findall(r"`([^`]+)`", text) for names, text in rows for name in re.findall(r"`([^`]+)`", names)}


def test_real_inclusion_rulings_hold_only_the_documented_fields_and_values():
    fields = _documented_ruling_fields()
    assert list(fields) == ["week", "title", "link", "inclusion", "seen", "knew_model_answer", "reason", "decided"]
    assert (fields["inclusion"], fields["seen"]) == (["收", "不收", "未定"], ["標題", "摘要", "內文"])
    rows = _spec_rows("inclusion-rulings.jsonl")
    assert Counter(r["inclusion"] for r in rows) == {"收": 33, "不收": 125, "未定": 2}
    assert Counter(r["seen"] for r in rows) == {"標題": 59, "摘要": 78, "內文": 23}
    assert Counter(r["knew_model_answer"] for r in rows) == {False: 150, True: 10}
    assert {type(r["knew_model_answer"]) for r in rows} == {bool}
    for r in rows:
        assert list(r) == list(fields), r["link"]
        assert r["reason"].strip() and re.fullmatch(r"2026-12-\d\d", r["decided"]), r["link"]


def test_real_inclusion_rulings_match_the_baseline_and_none_is_off_topic():
    """收錄價值跟離題是兩個條件（SC-002）：這裡的每一列，基準套用改判之後都是切題。"""
    rows = _spec_rows("inclusion-rulings.jsonl")
    base = {(r["week"], r["link"]): r for r in m.load_baseline(m.BASELINE_FILE, m.REVISIONS_FILE)[0]}
    assert len({(r["week"], r["link"]) for r in rows}) == len(rows) == 160
    found = [base.get((r["week"], r["link"]), {}) for r in rows]
    assert [r["link"] for r, b in zip(rows, found) if (b.get("title"), b.get("verdict")) != (r["title"], "切題")] == []
