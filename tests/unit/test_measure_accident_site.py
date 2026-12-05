"""spec 021 Unit 5（T020）：`scripts/measure_accident_site.py` 的抓原文、退回、快取、參考集對照與唯讀。全部離線：
假 Supabase client、假 requests session 與 GN 解碼，sleep 與時鐘換掉；`dotenv.load_dotenv` 換成記錄器，真的 `.env` 不載入。
新聞句子都是測試自己寫的字面值。"""
import glob
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import requests

_REPO = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, _REPO)

import scripts.measure_accident_site as m  # noqa: E402
import src.analyzer as analyzer  # noqa: E402
from src.gn_resolver import _HEADERS  # noqa: E402

REAL_IS_GITIGNORED = m.is_gitignored
WEEK, TOPIC, DIGEST = "2026-09-28", "機車事故 · 新聞", "道安政策 · 彙整"
RID = "rep-hot-1"

GN = "https://news.google.com/rss/articles/CBMiTESTLINK0001?oc=5"
GN_URL = "https://news.example.com/a/1"
DIRECT = "https://news.example.com/a/2"
THIRD = "https://news.example.com/a/3"

AT_CROSSING = "高雄市苓雅區光華二路與建國街口今天下午發生車禍，一人受傷。"
ON_SEGMENT = "一輛轎車行經中山路二段路段時失控撞上路樹。"
NOWHERE = "一名男子騎機車自撞路旁電線桿，送醫後仍宣告不治。"
TWO_CROSSINGS = "上午在中山路與民生路口發生一起車禍。下午又在成功路與和平路口發生另一起。"
SUMMARY_AT_CROSSING = "員警在中正路和成功街口攔下一輛機車，駕駛酒測值超標。"
SUMMARY_NOWHERE = "一名男子騎機車自撞路旁電線桿，送醫後仍宣告不治，警方調查肇因。"


def art(link, title, summary):
    return {"link": link, "title": title, "summary": summary}


# 資料庫只有標題（摘要是標題複讀），標題本身寫了路口：照樣不從標題猜
TITLE_ONLY = art(GN, "光華二路與建國街口車禍 - 某報", "光華二路與建國街口車禍 某報")
WITH_SUMMARY = art(DIRECT, "轎車失控撞樹", SUMMARY_AT_CROSSING)
NO_PLACE_SUMMARY = art(THIRD, "男子騎車路口遭撞", SUMMARY_NOWHERE)


def page(*paras, charset="utf-8"):
    return (f"<html><head><meta charset='{charset}'></head><body>"
            + "".join(f"<p>{p}</p>" for p in paras) + "</body></html>").encode(charset)


def resp(body=b"", status=200, content_type="text/html"):
    return SimpleNamespace(status_code=status, content=body, headers={"Content-Type": content_type})


def key_path(tmp_path, link):
    return tmp_path / "cache" / "html" / (hashlib.sha256(link.encode("utf-8")).hexdigest() + ".html")


# ── 假 Supabase client：eq／in_ 真的過濾；select 以外的方法一被呼叫就記進 writes

class FakeQuery:
    def __init__(self, client, table, rows):
        self.client, self.table, self.rows = client, table, list(rows)

    def eq(self, col, val):
        self.rows = [r for r in self.rows if r.get(col) == val]
        return self

    def in_(self, col, vals):
        self.client.in_calls.append((self.table, list(vals)))
        self.rows = [r for r in self.rows if r.get(col) in vals]
        return self

    def __getattr__(self, name):
        return lambda *a, **k: self

    def execute(self):
        return SimpleNamespace(data=[dict(r) for r in self.rows])


class FakeTable:
    def __init__(self, client, name):
        self.client, self.name = client, name

    def select(self, *cols, **kw):
        self.client.selects.append(self.name)
        return FakeQuery(self.client, self.name, self.client.tables.get(self.name, []))

    def __getattr__(self, method):
        return lambda *a, **k: self.client.writes.append((self.name, method)) or FakeQuery(self.client, self.name, [])


class FakeClient:
    def __init__(self, tables):
        self.tables = tables
        self.selects, self.in_calls, self.writes = [], [], []

    def table(self, name):
        return FakeTable(self, name)

    def rpc(self, *a, **k):
        self.writes.append(("rpc", a))
        return FakeQuery(self, "rpc", [])


def report_row(id_, topic, links, week=WEEK):
    return {"id": id_, "week_start_date": week, "topic_label": topic,
            "source_article_links": [{"link": link, "title": "t", "summary": "s"} for link in links]}


def db(*articles, rid=RID, topic=TOPIC, extra_reports=(), extra_articles=()):
    return FakeClient({"hot_topic_reports": [report_row(rid, topic, [a["link"] for a in articles]), *extra_reports],
                       "articles": [*articles, *extra_articles]})


# ── 共用的邊界：網路、sleep、時鐘、gitignore、Gemini、.env ─────────────────

@pytest.fixture(autouse=True)
def net(monkeypatch):
    state = SimpleNamespace(gn={}, pages={}, decodes=[], gets=[], posts=[], header_ok=[], timeouts=[], sleeps=[])

    class Session:
        def get(self, url, headers=None, timeout=None):
            state.gets.append(url)
            state.header_ok.append(headers == _HEADERS)
            state.timeouts.append(timeout)
            r = state.pages.get(url, requests.ConnectionError("測試沒準備這個網址"))
            if isinstance(r, Exception):
                raise r
            return r

        def post(self, url, *a, **k):
            state.posts.append(url)
            raise requests.ConnectionError("測試不准 POST")

    def resolve(session, link):
        state.decodes.append(link)
        v = state.gn[link]
        if isinstance(v, Exception):
            raise v
        return v

    monkeypatch.setattr(m.requests, "Session", Session)
    monkeypatch.setattr(m, "resolve_gn_link", resolve)
    monkeypatch.setattr(m.time, "sleep", state.sleeps.append)
    monkeypatch.setattr(m, "is_gitignored", lambda path: True)
    monkeypatch.setattr(m, "_now", lambda: datetime(2026, 12, 5, 8, 0, 0, tzinfo=timezone.utc))
    return state


@pytest.fixture(autouse=True)
def gemini(monkeypatch):
    calls = []
    monkeypatch.setattr(analyzer, "_call_gemini", lambda *a, **k: calls.append(a) or "")
    return calls


@pytest.fixture(autouse=True)
def env_loads(monkeypatch):
    calls = []
    monkeypatch.setattr("dotenv.load_dotenv", lambda path=None, **k: calls.append(path) or True)
    return calls


def run(monkeypatch, fake, tmp_path, *args):
    monkeypatch.setattr("src.storage._get_client", lambda: fake)
    return m.main([*args, "--cache", str(tmp_path / "cache"), "--out", str(tmp_path / "out")])


def reports(monkeypatch, fake, tmp_path, spec=f"{WEEK}:{TOPIC}"):
    return run(monkeypatch, fake, tmp_path, "--reports", spec)


def reference(monkeypatch, fake, tmp_path, rows):
    path = tmp_path / "reference.json"
    path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return run(monkeypatch, fake, tmp_path, "--reference", str(path))


def ref_row(link, level, roads, event, article_id=1, rid=RID):
    return {"report_id": rid, "article_id": article_id, "link": link, "level": level, "roads": roads, "event": event}


def output(tmp_path):
    files = glob.glob(str(tmp_path / "out" / "measure-*.json"))
    assert len(files) == 1, files
    assert os.path.exists(files[0][:-len(".json")] + ".md")
    with open(files[0], encoding="utf-8") as f:
        return json.load(f)


def located(tmp_path, i=0):
    return output(tmp_path)["accidents"][i]["location"]


def lines(capsys):
    return capsys.readouterr().out.splitlines()


# ── 抓原文：資料庫只有標題也照樣抓 ─────────────────────────────

def test_title_only_article_still_fetches_the_body_and_locates_from_it(monkeypatch, tmp_path, net, capsys):
    net.gn[GN], net.pages[GN_URL] = GN_URL, resp(page(AT_CROSSING))
    assert reports(monkeypatch, db(TITLE_ONLY), tmp_path) == 0
    loc = located(tmp_path)
    assert (loc["level"], loc["roads"], loc["source"], loc["reason"]) == (
        "intersection", ["光華二路", "建國街"], "body", None)
    assert (loc["quote"], loc["fallback_reason"]) == (AT_CROSSING, None)
    assert (net.decodes, net.gets) == ([GN], [GN_URL])
    assert not [x for x in lines(capsys) if x.startswith("定位：")]


def test_a_direct_link_is_fetched_without_gn_decoding(monkeypatch, tmp_path, net):
    net.pages[DIRECT] = resp(page(ON_SEGMENT))
    assert reports(monkeypatch, db(WITH_SUMMARY), tmp_path) == 0
    assert (located(tmp_path)["level"], net.decodes, net.gets) == ("segment", [], [DIRECT])


# ── 退回標題＋摘要：每一條都印原因（FR-006） ──────────────────────

@pytest.mark.parametrize("setup, reason", [
    (lambda net: net.gn.update({GN: None}), "gn_decode_failed"),
    (lambda net: net.gn.update({GN: requests.HTTPError(response=SimpleNamespace(status_code=429))}), "http_429"),
    (lambda net: net.gn.update({GN: ValueError("解碼壞掉")}), "fetch_error"),
    (lambda net: net.gn.update({GN: requests.HTTPError("沒有回應")}), "fetch_error"),
    (lambda net: net.gn.update({GN: GN_URL}) or net.pages.update({GN_URL: resp(status=403)}), "http_403"),
    (lambda net: net.gn.update({GN: GN_URL}) or net.pages.update({GN_URL: resp(status=400)}), "http_400"),
    (lambda net: net.gn.update({GN: GN_URL}) or net.pages.update({GN_URL: requests.ConnectionError("斷線")}), "fetch_error"),
    (lambda net: net.gn.update({GN: GN_URL}) or net.pages.update({GN_URL: resp(page("太短的段落"))}), "empty_body"),
])
def test_fetch_failure_prints_the_reason_and_falls_back_to_title_and_summary(monkeypatch, tmp_path, net, capsys, setup, reason):
    setup(net)
    assert reports(monkeypatch, db(art(GN, "轎車失控撞樹", SUMMARY_AT_CROSSING)), tmp_path) == 0
    out = lines(capsys)
    assert f"定位：{RID} [1] 退回標題＋摘要：{reason}" in out
    assert not [x for x in out if x.startswith(f"定位：{RID} [1] 定位不到")]
    loc = located(tmp_path)
    assert (loc["level"], loc["roads"], loc["source"], loc["reason"], loc["fallback_reason"]) == (
        "intersection", ["中正路", "成功街"], "title_summary", None, reason)
    assert loc["quote"] == SUMMARY_AT_CROSSING


def test_fallback_strips_html_tags_from_the_summary(monkeypatch, tmp_path, net):
    net.pages[DIRECT] = resp(status=403)
    tagged = art(DIRECT, "轎車失控撞樹", "員警在<b>中正路</b>和成功街口攔下一輛機車，駕駛酒測值超標。")
    assert reports(monkeypatch, db(tagged), tmp_path) == 0
    assert located(tmp_path)["roads"] == ["中正路", "成功街"]


@pytest.mark.parametrize("summary, reason", [(SUMMARY_NOWHERE, "no_location_in_text"), (TWO_CROSSINGS, "multiple_events")])
def test_fallback_without_a_place_prints_the_locating_cause_and_keeps_the_fetch_reason(
        monkeypatch, tmp_path, net, capsys, summary, reason):
    net.pages[THIRD] = resp(status=404)
    assert reports(monkeypatch, db(art(THIRD, "男子騎車路口遭撞", summary)), tmp_path) == 0
    out = lines(capsys)
    assert f"定位：{RID} [1] 退回標題＋摘要：http_404" in out
    assert f"定位：{RID} [1] 定位不到：{reason}" in out
    assert f"定位：{RID} [1] 定位不到：http_404" not in out
    loc = located(tmp_path)
    assert (loc["level"], loc["source"], loc["reason"], loc["fallback_reason"]) == ("none", "title_summary", reason, "http_404")


def test_title_only_and_no_body_is_unlocated_title_only_without_guessing_from_the_title(monkeypatch, tmp_path, net, capsys):
    net.gn[GN] = None
    assert reports(monkeypatch, db(TITLE_ONLY), tmp_path) == 0
    out = lines(capsys)
    assert f"定位：{RID} [1] 退回標題＋摘要：gn_decode_failed" in out
    assert f"定位：{RID} [1] 定位不到：title_only" in out
    assert located(tmp_path) == {"level": "none", "city": None, "district": None, "roads": [], "quote": None,
                                 "source": "title_summary", "reason": "title_only", "fallback_reason": "gn_decode_failed"}


@pytest.mark.parametrize("body, reason", [(NOWHERE, "no_location_in_text"), (TWO_CROSSINGS, "multiple_events")])
def test_body_without_one_place_prints_unlocated(monkeypatch, tmp_path, net, capsys, body, reason):
    net.pages[DIRECT] = resp(page(*body.split("。")))
    assert reports(monkeypatch, db(WITH_SUMMARY), tmp_path) == 0
    assert f"定位：{RID} [1] 定位不到：{reason}" in lines(capsys)
    loc = located(tmp_path)
    assert (loc["level"], loc["source"], loc["reason"], loc["fallback_reason"]) == ("none", "body", reason, None)


# ── 內文：<p> 段落 15 字以上 ─────────────────────────────────

def test_body_text_keeps_paragraphs_of_15_characters_and_drops_14():
    assert m.body_text(page("甲" * 15, "乙" * 14)) == "甲" * 15


def test_body_text_does_not_split_a_road_name_across_inline_tags():
    raw = "<p>中山路<a href='/x'>與</a>民生路口發生車禍，一人受傷。</p>".encode("utf-8")
    assert m.body_text(raw) == "中山路與民生路口發生車禍，一人受傷。"


def test_body_text_reads_the_meta_charset():
    assert m.body_text(page(AT_CROSSING, charset="big5")) == AT_CROSSING


def test_body_text_reads_the_header_charset_when_the_page_has_no_meta():
    raw = f"<p>{AT_CROSSING}</p>".encode("big5")
    assert m.body_text(raw, "text/html; charset=big5") == AT_CROSSING


# ── 快取：鍵是資料庫存的 link 原字串的 SHA-256 ─────────────────────

def test_cache_hit_skips_decoding_fetching_and_waiting(monkeypatch, tmp_path, net):
    path = key_path(tmp_path, GN)
    path.parent.mkdir(parents=True)
    path.write_bytes(page(AT_CROSSING))
    assert reports(monkeypatch, db(TITLE_ONLY), tmp_path) == 0
    assert (net.decodes, net.gets, net.sleeps) == ([], [], [])
    assert (located(tmp_path)["level"], located(tmp_path)["source"]) == ("intersection", "body")


def test_a_fetched_page_is_stored_under_the_link_key_and_reused(monkeypatch, tmp_path, net):
    body = page(AT_CROSSING)
    net.gn[GN], net.pages[GN_URL] = GN_URL, resp(body)
    assert reports(monkeypatch, db(TITLE_ONLY), tmp_path) == 0
    assert key_path(tmp_path, GN).read_bytes() == body
    net.decodes.clear()
    net.gets.clear()
    for f in glob.glob(str(tmp_path / "out" / "*")):
        os.remove(f)
    assert reports(monkeypatch, db(TITLE_ONLY), tmp_path) == 0
    assert (net.decodes, net.gets) == ([], [])
    assert located(tmp_path)["roads"] == ["光華二路", "建國街"]


def test_a_failed_fetch_is_not_cached(monkeypatch, tmp_path, net):
    net.pages[DIRECT] = resp(page(AT_CROSSING), status=403)
    assert reports(monkeypatch, db(WITH_SUMMARY), tmp_path) == 0
    assert not key_path(tmp_path, DIRECT).exists()


# ── 間隔與 UA（research R4） ──────────────────────────────────

def test_each_network_fetch_is_followed_by_one_second(monkeypatch, tmp_path, net):
    net.gn[GN], net.pages[GN_URL] = GN_URL, resp(page(AT_CROSSING))
    net.pages[DIRECT] = resp(status=500)
    net.pages[THIRD] = resp(page(NOWHERE))
    assert reports(monkeypatch, db(TITLE_ONLY, WITH_SUMMARY, NO_PLACE_SUMMARY), tmp_path) == 0
    assert net.sleeps == [1.0, 1.0, 1.0]


def test_pages_are_fetched_with_the_gn_resolver_headers(monkeypatch, tmp_path, net):
    net.pages[DIRECT] = resp(page(AT_CROSSING))
    assert reports(monkeypatch, db(WITH_SUMMARY), tmp_path) == 0
    assert net.header_ok == [True]


def test_pages_are_fetched_with_a_timeout(monkeypatch, tmp_path, net):
    net.pages[DIRECT] = resp(page(AT_CROSSING))
    assert reports(monkeypatch, db(WITH_SUMMARY), tmp_path) == 0
    assert len(net.timeouts) == 1 and net.timeouts[0] is not None


# ── --cache 不在 gitignored 的路徑底下就拒跑（T016） ─────────────────

def test_cache_outside_a_gitignored_path_is_refused_before_anything_runs(monkeypatch, tmp_path, net, capsys, env_loads):
    asked = []
    monkeypatch.setattr(m, "is_gitignored", lambda path: asked.append(path) or False)
    fake = db(WITH_SUMMARY)
    net.pages[DIRECT] = resp(page(AT_CROSSING))
    assert reports(monkeypatch, fake, tmp_path) == 1
    assert asked == [str(tmp_path / "cache")]
    assert "拒跑" in capsys.readouterr().err
    assert (fake.selects, net.gets, env_loads) == ([], [], [])
    assert not (tmp_path / "out").exists() and not (tmp_path / "cache").exists()


def test_out_outside_a_gitignored_path_is_refused_before_anything_runs(monkeypatch, tmp_path, net, capsys, env_loads):
    asked = []
    monkeypatch.setattr(m, "is_gitignored", lambda path: asked.append(path) or path != str(tmp_path / "out"))
    fake = db(WITH_SUMMARY)
    net.pages[DIRECT] = resp(page(AT_CROSSING))
    assert reports(monkeypatch, fake, tmp_path) == 1
    assert asked == [str(tmp_path / "cache"), str(tmp_path / "out")]
    err = capsys.readouterr().err
    assert "--out" in err and "拒跑" in err and "原句" in err
    assert (fake.selects, net.gets, env_loads) == ([], [], [])
    assert not (tmp_path / "out").exists() and not (tmp_path / "cache").exists()


def test_the_real_gitignore_check():
    assert REAL_IS_GITIGNORED(os.path.join(m._REPO_ROOT, ".cache", "accident_site")) is True
    assert REAL_IS_GITIGNORED(os.path.join(m._REPO_ROOT, "specs")) is False


def test_a_path_outside_the_repo_is_not_gitignored(tmp_path):
    assert REAL_IS_GITIGNORED(str(tmp_path / "cache")) is False


# ── --reports：每篇定位，不判事故 ───────────────────────────────

def test_reports_locates_every_article_and_does_not_judge_accidents(monkeypatch, tmp_path, net, capsys):
    net.gn[GN], net.pages[GN_URL] = GN_URL, resp(page(AT_CROSSING))
    net.pages[DIRECT] = resp(page(ON_SEGMENT))
    net.pages[THIRD] = resp(page(NOWHERE))
    assert reports(monkeypatch, db(TITLE_ONLY, WITH_SUMMARY, NO_PLACE_SUMMARY), tmp_path) == 0
    data = output(tmp_path)
    assert [(a["report_id"], a["article_ids"], a["event"], a["links"], a["location"]["level"]) for a in data["accidents"]] == [
        (RID, [1], None, [GN], "intersection"), (RID, [2], None, [DIRECT], "segment"), (RID, [3], None, [THIRD], "none")]
    assert data["summary"]["located"] == {"intersection": 1, "segment": 1, "none": 1}
    assert "reference" not in data
    last = lines(capsys)[-1]
    assert last.startswith("量測完成：3 篇（不判事故）；路口 1、路段 1、定位不到 1；")


def test_reports_reads_more_than_one_report_and_skips_a_digest_with_a_line(monkeypatch, tmp_path, net, capsys):
    other = art("https://news.example.com/b/1", "另一篇", SUMMARY_NOWHERE)
    net.pages[DIRECT] = resp(page(AT_CROSSING))
    net.pages[other["link"]] = resp(page(ON_SEGMENT))
    fake = db(WITH_SUMMARY, extra_articles=[other], extra_reports=[
        report_row("rep-hot-2", "行人事故 · 新聞", [other["link"]], week="2026-10-05"),
        report_row("rep-digest", DIGEST, [THIRD], week="2026-10-05")])
    spec = f"{WEEK}:{TOPIC},2026-10-05:行人事故 · 新聞,2026-10-05:{DIGEST}"
    assert reports(monkeypatch, fake, tmp_path, spec) == 0
    out = lines(capsys)
    assert f"報告：2026-10-05「{DIGEST}」是彙整，不定位（只量三軸）" in out
    data = output(tmp_path)
    assert [(a["report_id"], a["location"]["level"]) for a in data["accidents"]] == [
        (RID, "intersection"), ("rep-hot-2", "segment")]
    assert data["run"]["reports"] == [RID, "rep-hot-2"]
    assert THIRD not in [link for _, links in fake.in_calls for link in links]
    assert out[-1].startswith("量測完成：2 篇（不判事故）；路口 1、路段 1、定位不到 0；")


def test_links_beyond_one_batch_are_all_read_in_order(monkeypatch, tmp_path, net):
    many = [art(f"https://news.example.com/n/{i}", f"標題{i}", SUMMARY_NOWHERE) for i in range(m.BATCH + 2)]
    for a in many:
        net.pages[a["link"]] = resp(page(NOWHERE))
    fake = db(*many)
    assert reports(monkeypatch, fake, tmp_path) == 0
    assert [a["links"] for a in output(tmp_path)["accidents"]] == [[a["link"]] for a in many]
    assert all(len(links) <= m.BATCH for table, links in fake.in_calls if table == "articles")


def test_a_reports_item_without_week_and_topic_stops_the_run(monkeypatch, tmp_path, capsys):
    assert reports(monkeypatch, db(WITH_SUMMARY), tmp_path, f"{WEEK}:{TOPIC},只有主題") == 1
    assert "--reports 的「只有主題」不是 <週次:主題>" in capsys.readouterr().err


def test_a_missing_report_stops_the_run(monkeypatch, tmp_path, capsys):
    assert reports(monkeypatch, db(WITH_SUMMARY), tmp_path, f"{WEEK}:不存在的主題") == 1
    assert "找不到" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_a_report_article_missing_from_articles_stops_the_run(monkeypatch, tmp_path, capsys):
    fake = FakeClient({"hot_topic_reports": [report_row(RID, TOPIC, [DIRECT])], "articles": []})
    assert reports(monkeypatch, fake, tmp_path) == 1
    assert DIRECT in capsys.readouterr().err


# ── --reference：只量列出的篇，報告 id＋[i] 對，逐篇比 ───────────────────

def test_reference_measures_only_the_listed_articles(monkeypatch, tmp_path, net):
    net.pages[DIRECT] = resp(page(AT_CROSSING))
    rows = [ref_row(DIRECT, "intersection", ["光華二路", "建國街"], "e1", article_id=2)]
    assert reference(monkeypatch, db(TITLE_ONLY, WITH_SUMMARY, NO_PLACE_SUMMARY), tmp_path, rows) == 0
    assert (net.decodes, net.gets) == ([], [DIRECT])
    data = output(tmp_path)
    assert [(r["report_id"], r["article_id"], r["agree"]) for r in data["reference"]] == [(RID, 2, True)]


def test_the_same_index_in_two_reports_is_not_mixed_up(monkeypatch, tmp_path, net):
    other = art("https://news.example.com/b/1", "另一篇", SUMMARY_NOWHERE)
    net.pages[DIRECT] = resp(page(AT_CROSSING))
    net.pages[other["link"]] = resp(page(ON_SEGMENT))
    fake = db(WITH_SUMMARY, extra_articles=[other], extra_reports=[report_row("rep-hot-2", TOPIC, [other["link"]])])
    rows = [ref_row(other["link"], "segment", ["中山路2段"], "e2", rid="rep-hot-2"),
            ref_row(DIRECT, "intersection", ["光華二路", "建國街"], "e1")]
    assert reference(monkeypatch, fake, tmp_path, rows) == 0
    data = output(tmp_path)
    assert [(r["report_id"], r["article_id"], r["got"]["roads"], r["agree"]) for r in data["reference"]] == [
        ("rep-hot-2", 1, ["中山路2段"], True), (RID, 1, ["光華二路", "建國街"], True)]


def test_agree_wrong_and_missed(monkeypatch, tmp_path, net, capsys):
    for link, body in ((GN_URL, AT_CROSSING), (DIRECT, AT_CROSSING), (THIRD, NOWHERE)):
        net.pages[link] = resp(page(body))
    net.gn[GN] = GN_URL
    fourth = art("https://news.example.com/a/4", "第四篇", SUMMARY_NOWHERE)
    net.pages[fourth["link"]] = resp(page(AT_CROSSING))
    rows = [ref_row(GN, "intersection", ["建國街", "光華二路"], "e1", 1),
            ref_row(DIRECT, "intersection", ["光華二路", "建國路"], "e2", 2),
            ref_row(THIRD, "intersection", ["中山路", "民生路"], "e3", 3),
            ref_row(fourth["link"], "segment", ["光華二路"], "e4", 4)]
    assert reference(monkeypatch, db(TITLE_ONLY, WITH_SUMMARY, NO_PLACE_SUMMARY, fourth), tmp_path, rows) == 0
    data = output(tmp_path)
    assert [r["agree"] for r in data["reference"]] == [True, False, False, False]
    assert data["summary"]["reference"] == {"agree": 1, "wrong": 2, "missed": 1}
    assert data["reference"][0]["expected"] == {"level": "intersection", "roads": ["建國街", "光華二路"]}
    assert lines(capsys)[-1].startswith("量測完成：事故 4 件、4 篇；路口 3、路段 0、定位不到 1；")


def test_agree_normalises_the_expected_roads():
    got = {"level": "intersection", "roads": ["台灣大道3段", "文心路"]}
    assert m.agree({"level": "intersection", "roads": ["文心路", "臺灣大道三段"]}, got) is True


@pytest.mark.parametrize("expected, got", [(["中山路", "民生路"], ["中山路"]), (["中山路"], ["中山路", "民生路"])])
def test_one_road_more_or_less_on_the_same_level_is_wrong(expected, got):
    exp, loc = {"level": "intersection", "roads": expected}, {"level": "intersection", "roads": got}
    assert (m.agree(exp, loc), m.verdict(exp, loc)) == (False, "wrong")


def test_agree_when_both_sides_are_unlocated():
    assert m.agree({"level": "none", "roads": []}, {"level": "none", "roads": []}) is True


def test_articles_of_one_event_are_one_accident(monkeypatch, tmp_path, net, capsys):
    net.pages[DIRECT] = resp(page(NOWHERE))
    net.pages[THIRD] = resp(page(AT_CROSSING))
    rows = [ref_row(DIRECT, "intersection", ["光華二路", "建國街"], "e1", 2),
            ref_row(THIRD, "intersection", ["光華二路", "建國街"], "e1", 3)]
    assert reference(monkeypatch, db(TITLE_ONLY, WITH_SUMMARY, NO_PLACE_SUMMARY), tmp_path, rows) == 0
    data = output(tmp_path)
    assert len(data["accidents"]) == 1
    acc = data["accidents"][0]
    assert (acc["report_id"], acc["article_ids"], acc["event"], acc["links"]) == (RID, [2, 3], "e1", [DIRECT, THIRD])
    assert acc["location"]["roads"] == ["光華二路", "建國街"]
    assert lines(capsys)[-1].startswith("量測完成：事故 1 件、2 篇；路口 1、路段 0、定位不到 1；")


def reference_with_a_digest_row(monkeypatch, tmp_path, net):
    net.pages[DIRECT] = resp(page(AT_CROSSING))
    net.pages[THIRD] = resp(page(ON_SEGMENT))
    fake = db(WITH_SUMMARY, extra_articles=[NO_PLACE_SUMMARY],
              extra_reports=[report_row("rep-digest", DIGEST, [THIRD], week="2026-10-05")])
    rows = [ref_row(THIRD, "segment", ["中山路2段"], "e9", rid="rep-digest"),
            ref_row(DIRECT, "intersection", ["光華二路", "建國街"], "e1")]
    return reference(monkeypatch, fake, tmp_path, rows)


def test_reference_prints_a_line_for_a_digest_report(monkeypatch, tmp_path, net, capsys):
    assert reference_with_a_digest_row(monkeypatch, tmp_path, net) == 0
    assert f"報告：2026-10-05「{DIGEST}」是彙整，不定位（只量三軸）" in lines(capsys)


def test_reference_measures_none_of_a_digest_reports_rows(monkeypatch, tmp_path, net):
    assert reference_with_a_digest_row(monkeypatch, tmp_path, net) == 0
    data = output(tmp_path)
    assert [(r["report_id"], r["event"]) for r in data["reference"]] == [(RID, "e1")]
    assert [a["report_id"] for a in data["accidents"]] == [RID]
    assert (net.gets, data["run"]["reports"]) == ([DIRECT], [RID])


def test_one_event_across_two_reports_stops_the_run(monkeypatch, tmp_path, net, capsys):
    other = art("https://news.example.com/b/1", "另一篇", SUMMARY_NOWHERE)
    net.pages[DIRECT] = resp(page(AT_CROSSING))
    net.pages[other["link"]] = resp(page(AT_CROSSING))
    fake = db(WITH_SUMMARY, extra_articles=[other], extra_reports=[report_row("rep-hot-2", TOPIC, [other["link"]])])
    rows = [ref_row(DIRECT, "intersection", ["光華二路", "建國街"], "e1"),
            ref_row(other["link"], "intersection", ["光華二路", "建國街"], "e1", rid="rep-hot-2")]
    assert reference(monkeypatch, fake, tmp_path, rows) == 1
    assert "event e1 跨了不只一份報告" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_reference_link_that_is_not_the_reports_index_stops_the_run(monkeypatch, tmp_path, capsys):
    rows = [ref_row(THIRD, "intersection", ["光華二路", "建國街"], "e1", article_id=2)]
    assert reference(monkeypatch, db(TITLE_ONLY, WITH_SUMMARY, NO_PLACE_SUMMARY), tmp_path, rows) == 1
    assert "[2]" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_reference_row_missing_a_key_stops_the_run(monkeypatch, tmp_path, capsys):
    row = ref_row(DIRECT, "intersection", ["光華二路", "建國街"], "e1", article_id=2)
    del row["event"]
    assert reference(monkeypatch, db(TITLE_ONLY, WITH_SUMMARY), tmp_path, [row]) == 1
    assert "參考集第 1 筆缺 event" in capsys.readouterr().err


def test_reference_report_that_does_not_exist_stops_the_run(monkeypatch, tmp_path, capsys):
    rows = [ref_row(DIRECT, "intersection", ["光華二路", "建國街"], "e1", rid="no-such-report")]
    assert reference(monkeypatch, db(WITH_SUMMARY), tmp_path, rows) == 1
    assert "no-such-report" in capsys.readouterr().err


# ── 輸出 ─────────────────────────────────────────────

def test_output_files_and_shape(monkeypatch, tmp_path, net, capsys):
    net.pages[DIRECT] = resp(page(AT_CROSSING))
    assert reports(monkeypatch, db(WITH_SUMMARY), tmp_path) == 0
    stem = tmp_path / "out" / "measure-20261205T080000Z"
    assert os.path.exists(f"{stem}.json") and os.path.exists(f"{stem}.md")
    data = output(tmp_path)
    assert data["run"] == {"started_at": "2026-12-05T08:00:00+00:00", "reports": [RID], "police": {}}
    assert data["summary"]["match"] == {}
    assert set(data["accidents"][0]) == {"report_id", "article_ids", "event", "links", "location"}
    assert set(data["accidents"][0]["location"]) == {
        "level", "city", "district", "roads", "quote", "source", "reason", "fallback_reason"}
    out = lines(capsys)
    assert out[-2] == f"輸出：{stem}.json、{stem}.md"
    assert out[-1].startswith("量測完成：")


def test_md_row_shows_the_locating_cause_and_the_fetch_reason(monkeypatch, tmp_path, net):
    net.pages[THIRD] = resp(status=404)
    assert reports(monkeypatch, db(NO_PLACE_SUMMARY), tmp_path) == 0
    md = open(glob.glob(str(tmp_path / "out" / "*.md"))[0], encoding="utf-8").read()
    assert "| 原因 | 退回原因 |" in md
    assert "| no_location_in_text | http_404 |" in md


def test_md_marks_each_reference_row(monkeypatch, tmp_path, net):
    net.pages[DIRECT] = resp(page(AT_CROSSING))
    rows = [ref_row(DIRECT, "intersection", ["光華二路", "建國路"], "e1", 2)]
    assert reference(monkeypatch, db(TITLE_ONLY, WITH_SUMMARY), tmp_path, rows) == 0
    md = open(glob.glob(str(tmp_path / "out" / "*.md"))[0], encoding="utf-8").read()
    assert "定錯" in md


# ── 唯讀（FR-013） ─────────────────────────────────────────

def test_module_source_never_references_an_upsert():
    with open(m.__file__, encoding="utf-8") as f:
        assert "upsert" not in f.read()


@pytest.mark.parametrize("mode", ["reports", "reference"])
def test_a_full_run_writes_nothing_reads_two_tables_and_calls_no_gemini(monkeypatch, tmp_path, net, gemini, mode):
    net.gn[GN], net.pages[GN_URL] = GN_URL, resp(page(AT_CROSSING))
    net.pages[DIRECT] = resp(status=403)
    fake = db(TITLE_ONLY, WITH_SUMMARY)
    if mode == "reports":
        assert reports(monkeypatch, fake, tmp_path) == 0
    else:
        rows = [ref_row(GN, "intersection", ["光華二路", "建國街"], "e1", 1),
                ref_row(DIRECT, "intersection", ["中正路", "成功街"], "e2", 2)]
        assert reference(monkeypatch, fake, tmp_path, rows) == 0
    assert fake.writes == []
    assert set(fake.selects) == {"hot_topic_reports", "articles"}
    assert (gemini, net.posts) == ([], [])


def test_loads_the_repo_env_file(monkeypatch, tmp_path, net, env_loads):
    net.pages[DIRECT] = resp(page(AT_CROSSING))
    reports(monkeypatch, db(WITH_SUMMARY), tmp_path)
    assert env_loads == [os.path.join(m._REPO_ROOT, ".env")]


# ── 正式管線不 import 定位模組（FR-007，靜態） ─────────────────────────

def pipeline_files() -> list:
    src = [p for p in glob.glob(os.path.join(_REPO, "src", "*.py")) if os.path.basename(p) != "accident_site.py"]
    return sorted(src + glob.glob(os.path.join(_REPO, "src", "pipeline", "*.py"))) + [
        os.path.join(_REPO, "main.py"), os.path.join(_REPO, "scripts", "traffic_weekly_analysis.py")]


def mentions_accident_site(source: str) -> bool:
    return "accident_site" in source


def test_the_pipeline_check_bites():
    assert mentions_accident_site("from src import accident_site\n")
    assert mentions_accident_site("from src.accident_site import locate\n")
    assert not mentions_accident_site("from src import analyzer\n")


def test_the_pipeline_list_covers_every_src_module_but_accident_site():
    names = {os.path.relpath(p, _REPO) for p in pipeline_files()}
    assert {"src/topic_scoring.py", "src/publisher.py", "src/filter.py", "src/main.py", "src/pipeline/traffic.py",
            "main.py", "scripts/traffic_weekly_analysis.py"} <= names
    assert "src/accident_site.py" not in names


def test_the_production_pipeline_never_imports_accident_site():
    for path in pipeline_files():
        with open(path, encoding="utf-8") as f:
            assert not mentions_accident_site(f.read()), path
