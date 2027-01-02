"""
Unit tests for gn_resolver — GN 連結判定、batchexecute 回應解析、
enrich_articles 的欄位更新規則與 per-item fail-soft。
"""
import json
import logging
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

import src.gn_resolver as gn
from src.gn_resolver import (
    _parse_batch_response,
    enrich_articles,
    is_gn_article_link,
)
from tests.unit.test_digest_inclusion_judge import missing_and_unknown, quoted_after


# ── is_gn_article_link ────────────────────────────────────────

def test_gn_rss_articles_link_matches():
    assert is_gn_article_link("https://news.google.com/rss/articles/CBMiVkFV")


def test_gn_articles_link_without_rss_matches():
    assert is_gn_article_link("https://news.google.com/articles/CBMiVkFV")


def test_publisher_link_does_not_match():
    assert not is_gn_article_link("https://udn.com/news/story/7326/9612655")


def test_empty_and_none_do_not_match():
    assert not is_gn_article_link("")
    assert not is_gn_article_link(None)


# ── _parse_batch_response ─────────────────────────────────────

def _batch_line(url):
    inner = json.dumps(["garturlres", url])
    return json.dumps([["wrb.fr", "Fbv4je", inner]])


def test_parse_batch_response_extracts_url():
    text = ")]}'\n\n123\n" + _batch_line("https://udn.com/news/story/1/2")
    assert _parse_batch_response(text) == "https://udn.com/news/story/1/2"


def test_parse_batch_response_rejects_gn_url():
    """解回來還是 news.google.com 表示沒解成功，不能當結果。"""
    text = _batch_line("https://news.google.com/articles/xyz")
    assert _parse_batch_response(text) is None


def test_parse_batch_response_rejects_non_http():
    assert _parse_batch_response(_batch_line("intent://foo")) is None


def test_parse_batch_response_garbage_returns_none():
    assert _parse_batch_response("Fbv4je not-json") is None
    assert _parse_batch_response(")]}'\n\nno match here") is None


# ── enrich_articles ───────────────────────────────────────────

GN_LINK = "https://news.google.com/rss/articles/CBMiVkFV"
REAL_URL = "https://udn.com/news/story/7326/9612655"
LONG_DESC = "為提升機車騎士交通安全觀念，台南市政府響應中央推動機車駕訓政策，攜手監理所加碼補助。"


def _article(**over):
    a = {"title": "機車事故占近8成", "link": GN_LINK,
         "summary": "機車事故占近8成 UDN", "image": ""}
    a.update(over)
    return a


def test_enrich_replaces_link_summary_image(monkeypatch):
    monkeypatch.setattr(gn, "resolve_gn_link", lambda s, l: REAL_URL)
    monkeypatch.setattr(gn, "fetch_og_meta",
                        lambda s, u: (LONG_DESC, "https://udn.com/img.jpg", ""))
    a = _article()
    stats = enrich_articles([a], throttle=0)
    assert a["link"] == REAL_URL
    assert a["summary"] == LONG_DESC
    assert a["image"] == "https://udn.com/img.jpg"
    assert stats == {"gn_total": 1, "resolved": 1, "summary_filled": 1,
                     "image_filled": 1, "errors": 0, "error_domains": {}, "published_from_page": 0}


def test_enrich_skips_non_gn_link(monkeypatch):
    def boom(*args):
        raise AssertionError("should not be called for non-GN links")
    monkeypatch.setattr(gn, "resolve_gn_link", boom)
    a = _article(link=REAL_URL)
    stats = enrich_articles([a], throttle=0)
    assert a["link"] == REAL_URL
    assert stats["gn_total"] == 0


def test_enrich_failure_keeps_original_fields(monkeypatch):
    def boom(session, link):
        raise RuntimeError("Google changed the API")
    monkeypatch.setattr(gn, "resolve_gn_link", boom)
    a = _article()
    stats = enrich_articles([a], throttle=0)
    assert a["link"] == GN_LINK
    assert a["summary"] == "機車事故占近8成 UDN"
    assert stats["errors"] == 1 and stats["resolved"] == 0


def test_enrich_unresolved_counts_error(monkeypatch):
    monkeypatch.setattr(gn, "resolve_gn_link", lambda s, l: None)
    a = _article()
    stats = enrich_articles([a], throttle=0)
    assert a["link"] == GN_LINK
    assert stats["errors"] == 1
    # resolve returning None (not raising) must still surface in 失敗網域, under the
    # GN domain, so a total decode outage isn't masked as "nothing blocked".
    assert stats["error_domains"] == {"news.google.com": None}


def test_error_domains_keeps_403_over_later_none(monkeypatch):
    """同一 publisher 先 403 後又出現無 status 的失敗，不能把 403 洗掉——
    403 才是被擋的訊號。"""
    monkeypatch.setattr(gn, "resolve_gn_link", lambda s, l: REAL_URL)
    calls = {"n": 0}

    def flaky(session, url):
        calls["n"] += 1
        if calls["n"] == 1:
            e = RuntimeError("blocked")
            e.response = type("R", (), {"status_code": 403})()
            raise e
        raise ConnectionError("transient")
    monkeypatch.setattr(gn, "fetch_og_meta", flaky)
    stats = enrich_articles([_article(), _article()], throttle=0)
    assert stats["error_domains"] == {"udn.com": 403}


def test_short_or_echo_desc_keeps_original_summary(monkeypatch):
    monkeypatch.setattr(gn, "resolve_gn_link", lambda s, l: REAL_URL)
    # 過短
    monkeypatch.setattr(gn, "fetch_og_meta", lambda s, u: ("太短", "", ""))
    a = _article()
    enrich_articles([a], throttle=0)
    assert a["summary"] == "機車事故占近8成 UDN"
    # 與標題完全相同（且湊滿長度門檻）
    long_title = "機" * 50
    monkeypatch.setattr(gn, "fetch_og_meta", lambda s, u: (long_title, "", ""))
    b = _article(title=long_title)
    enrich_articles([b], throttle=0)
    assert b["summary"] == "機車事故占近8成 UDN"


def test_existing_image_not_overwritten(monkeypatch):
    monkeypatch.setattr(gn, "resolve_gn_link", lambda s, l: REAL_URL)
    monkeypatch.setattr(gn, "fetch_og_meta",
                        lambda s, u: (LONG_DESC, "https://other.example/new.jpg", ""))
    a = _article(image="https://udn.com/original.jpg")
    stats = enrich_articles([a], throttle=0)
    assert a["image"] == "https://udn.com/original.jpg"
    assert stats["image_filled"] == 0


def test_og_meta_failure_after_resolve_keeps_summary(monkeypatch):
    """連結已還原後 og 抓取失敗：link 保留新值、summary/image 保持原樣。"""
    monkeypatch.setattr(gn, "resolve_gn_link", lambda s, l: REAL_URL)
    def boom(session, url):
        raise RuntimeError("publisher timeout")
    monkeypatch.setattr(gn, "fetch_og_meta", boom)
    a = _article()
    stats = enrich_articles([a], throttle=0)
    assert a["link"] == REAL_URL
    assert a["summary"] == "機車事故占近8成 UDN"
    assert stats["resolved"] == 1 and stats["errors"] == 1


def test_enrich_records_failing_publisher_domain(monkeypatch):
    """og 抓取失敗時，error_domains 記的是 publisher 網域＋HTTP status，
    而不是 news.google.com 連結——這是觀測被擋名單擴散的唯一訊號。"""
    monkeypatch.setattr(gn, "resolve_gn_link", lambda s, l: REAL_URL)

    class Blocked(Exception):
        def __init__(self):
            self.response = type("R", (), {"status_code": 403})()

    def boom(session, url):
        raise Blocked()
    monkeypatch.setattr(gn, "fetch_og_meta", boom)
    a = _article()
    stats = enrich_articles([a], throttle=0)
    assert stats["error_domains"] == {"udn.com": 403}


def test_error_domains_falls_back_to_gn_when_resolve_fails(monkeypatch):
    """resolve 階段就失敗（拿不到 publisher URL）時，網域記成 news.google.com，
    自然與 publisher 被擋的訊號區分開。"""
    def boom(session, link):
        raise RuntimeError("Google changed the API")
    monkeypatch.setattr(gn, "resolve_gn_link", boom)
    stats = enrich_articles([_article()], throttle=0)
    assert list(stats["error_domains"]) == ["news.google.com"]


# ── 送出的 UA 與 publisher 頁的解碼（2026-11-10） ─────────────────

class _Resp:
    def __init__(self, text="", content=b"", headers=None):
        self.text, self.content, self.headers = text, content, headers or {}

    def raise_for_status(self):
        pass


class _RecordingSession:
    """記下每個請求帶的 header；GET GN 頁回 decode 參數、POST 回 batch、其他 GET 回 publisher 頁。"""
    def __init__(self, page=b""):
        self.headers_seen, self.page = [], page

    def get(self, url, headers=None, timeout=None):
        self.headers_seen.append(headers)
        if "news.google.com" in url:
            return _Resp(text='data-n-a-id="I" data-n-a-ts="1" data-n-a-sg="S"')
        return _Resp(content=self.page, headers={"Content-Type": "text/html; charset=utf-8"})

    def post(self, url, data=None, headers=None, timeout=None):
        self.headers_seen.append(headers)
        return _Resp(text=")]}'\n\n" + _batch_line(REAL_URL))


def test_requests_identify_as_garyunewsbot_not_a_browser():
    """憲章 IV：GN 還原（GET＋POST）與 publisher 頁都送正式 UA；11-10 本機三輪量測，換 UA 不改變結果。"""
    session = _RecordingSession(page=b'<meta property="og:description" content="x">')
    assert gn.resolve_gn_link(session, GN_LINK) == REAL_URL
    gn.fetch_og_meta(session, REAL_URL)
    agents = [h["User-Agent"] for h in session.headers_seen]
    assert len(agents) == 3
    assert all("GaryuNewsBot" in ua and "Chrome" not in ua for ua in agents), agents


def test_declared_utf8_page_is_not_decoded_by_charset_guess(monkeypatch):
    """GNS-20261108-b6c：頁面宣告 utf-8 但位元組不全合法時，不交給偵測去猜（當時猜成 PT154／cp866 → 西里爾亂碼）。"""
    import bs4.dammit
    monkeypatch.setattr(bs4.dammit, "chardet_dammit", lambda s: "ptcp154")
    html = ('<html><head><meta charset="utf-8"><meta property="og:description" content="'
            + LONG_DESC + '"></head><body>').encode("utf-8") + b"\xe4\xba"  # 截在一個中文字中間
    desc, _, _ = gn.fetch_og_meta(_RecordingSession(page=html), REAL_URL)
    assert desc == LONG_DESC


# ── 媒體頁的刊出日期（GNS-20261108-a7k，2026-11-10） ─────────────────

def _page(head):
    return f"<html><head>{head}</head><body></body></html>".encode("utf-8")


def test_page_date_from_article_published_time_in_utc():
    head = '<meta property="article:published_time" content="2026-10-01T10:56:00+08:00">'
    _, _, published = gn.fetch_og_meta(_RecordingSession(page=_page(head)), REAL_URL)
    assert published == "2026-10-01T02:56:00+00:00"


def test_page_date_falls_back_to_jsonld_date_published():
    head = ('<script type="application/ld+json">{"@context": "https://schema.org", '
            '"@graph": [{"@type": "NewsArticle", "datePublished": "2019-03-05T08:00:00Z"}]}</script>')
    _, _, published = gn.fetch_og_meta(_RecordingSession(page=_page(head)), REAL_URL)
    assert published == "2019-03-05T08:00:00+00:00"


def test_page_without_date_returns_empty():
    _, _, published = gn.fetch_og_meta(_RecordingSession(page=_page('<meta property="og:title" content="t">')), REAL_URL)
    assert published == ""


def test_enrich_replaces_gn_published_with_page_date(monkeypatch):
    """GN 給的 published 跟刊出媒體對不上（公視 41 篇被固定成 09-14）；讀得到媒體頁日期就用它。"""
    monkeypatch.setattr(gn, "resolve_gn_link", lambda s, l: REAL_URL)
    monkeypatch.setattr(gn, "fetch_og_meta", lambda s, u: (LONG_DESC, "", "2019-03-05T08:00:00+00:00"))
    a = _article(published="2026-09-14T07:00:00+00:00")
    stats = enrich_articles([a], throttle=0)
    assert a["published"] == "2019-03-05T08:00:00+00:00"
    assert stats["published_from_page"] == 1


def test_enrich_keeps_gn_published_when_page_has_no_date(monkeypatch):
    monkeypatch.setattr(gn, "resolve_gn_link", lambda s, l: REAL_URL)
    monkeypatch.setattr(gn, "fetch_og_meta", lambda s, u: (LONG_DESC, "", ""))
    a = _article(published="2026-11-09T07:00:00+00:00")
    stats = enrich_articles([a], throttle=0)
    assert a["published"] == "2026-11-09T07:00:00+00:00"
    assert stats["published_from_page"] == 0


def test_summary_line_counts_page_dates(monkeypatch, caplog):
    """FOCUS (3) 逐字引用這行；「用媒體頁日期」是 0 時，看得出是頁面都沒日期，不是沒有舊文（`[充實後過時]` 只印擋下數）。"""
    import logging
    dates = iter(["2026-11-09T01:00:00+00:00", ""])
    monkeypatch.setattr(gn, "resolve_gn_link", lambda s, l: REAL_URL)
    monkeypatch.setattr(gn, "fetch_og_meta", lambda s, u: (LONG_DESC, "", next(dates)))
    with caplog.at_level(logging.INFO, logger="src.gn_resolver"):
        enrich_articles([_article(), _article()], throttle=0)
    assert "GN 充實：2 篇中 2 還原連結、2 補摘要、0 補圖、1 用媒體頁日期、0 失敗" in caplog.text


# ── #212 review N1、N3（2026-11-10） ───────────────────────────────

def test_big5_declared_page_decodes_cp950_only_characters():
    """N3：Python 的 big5 沒有 cp950 的擴充字（例「碁」），解壞會連帶吃掉前後字；瀏覽器把 big5 當 cp950。"""
    text = "碁交通部公告機車新制上路，騎士須注意相關規定與罰則內容說明"
    page = f'<meta property="og:description" content="{text}">'.encode("cp950")

    class S(_RecordingSession):
        def get(self, url, headers=None, timeout=None):
            return _Resp(content=page, headers={"Content-Type": "text/html; charset=big5"})
    desc, _, _ = gn.fetch_og_meta(S(), REAL_URL)
    assert desc == text


def _jsonld(*objs):
    return "".join(f'<script type="application/ld+json">{o}</script>' for o in objs)


RELATED = '{"@type": "ItemList", "itemListElement": [{"@type": "NewsArticle", "datePublished": "2023-06-30T16:00:00Z"}]}'


def test_jsonld_takes_the_article_not_a_related_item_listed_first():
    """N1：相關文章清單排在前面時，取的是頁面本身那篇 Article 的日期。"""
    head = _jsonld(RELATED, '{"@type": "NewsArticle", "datePublished": "2026-11-09T01:00:00Z"}')
    _, _, published = gn.fetch_og_meta(_RecordingSession(page=_page(head)), REAL_URL)
    assert published == "2026-11-09T01:00:00+00:00"


def test_article_date_without_timezone_does_not_fall_back_to_a_related_item():
    head = _jsonld(RELATED, '{"@type": ["NewsArticle"], "datePublished": "2026-11-09T09:00:00"}')
    _, _, published = gn.fetch_og_meta(_RecordingSession(page=_page(head)), REAL_URL)
    assert published == ""


# ── #212 review N4（GNS-20261110-sjc）：宣告編碼的優先序、刊出日期的來源順序、沒時區的日期不猜 ──

def test_header_charset_wins_over_meta_charset():
    resp = _Resp(headers={"Content-Type": "text/html; charset=big5"})
    assert gn._declared_charset(resp, b'<meta charset="utf-8">') == "cp950"


def test_meta_charset_is_used_when_header_has_none():
    resp = _Resp(headers={"Content-Type": "text/html"})
    assert gn._declared_charset(resp, b'<meta charset="shift_jis">') == "cp932"


def test_unknown_declared_charset_falls_back_to_detection():
    """宣告的編碼 Python 不認得時交給 bs4 偵測，不拿那個名字去解碼（#238 review 4ba610c-1）。"""
    text = "交通部公告機車新制上路，騎士須注意相關規定與罰則內容說明"
    page = f'<meta property="og:description" content="{text}">'.encode("utf-8")

    class S(_RecordingSession):
        def get(self, url, headers=None, timeout=None):
            return _Resp(content=page, headers={"Content-Type": "text/html; charset=x-bogus"})
    desc, _, _ = gn.fetch_og_meta(S(), REAL_URL)
    assert desc == text


def test_page_date_without_timezone_is_not_guessed():
    head = '<meta property="article:published_time" content="2026-10-01T10:56:00">'
    _, _, published = gn.fetch_og_meta(_RecordingSession(page=_page(head)), REAL_URL)
    assert published == ""


def test_meta_published_time_wins_over_jsonld():
    head = ('<meta property="article:published_time" content="2026-10-01T10:56:00+08:00">'
            '<script type="application/ld+json">{"@type": "NewsArticle", "datePublished": "2019-03-05T08:00:00Z"}</script>')
    _, _, published = gn.fetch_og_meta(_RecordingSession(page=_page(head)), REAL_URL)
    assert published == "2026-10-01T02:56:00+00:00"


# ── 抓內文（spec 022 T022，contracts/relevance-judge.md「抓內文」）─────────────────────

DROPPED = quoted_after("去掉 ")
BLOCKS = quoted_after("取裡面不再包 `p` 或 `div` 的 ")
KEPT = "交通局公告三處路口下月起啟用科技執法，取締闖紅燈與未禮讓行人的車輛，並列出每一處的取締時段。"
MORE = "警察局統計這三處路口去年共有四十二件事故，其中二十件跟未停讓有關，傷者有一半是六十五歲以上的行人。"
OTHER = "延伸閱讀：上個月另外兩處路口的號誌改成早開，行人可以比車輛先走五秒。"
BODY = f"{KEPT}\n{MORE}"
assert min(len(KEPT), len(MORE), len(OTHER)) >= 30 and len(BODY) >= 80
PARAS = f"<p>{KEPT}</p><p>{MORE}</p>"
FETCH_TIMEOUT = (5, 10)


class _PageSession:
    """假的 requests.Session：pages 把網址對到頁面、_Resp 或要丟的例外；seen 記下每個請求。"""
    def __init__(self, pages):
        self.pages, self.seen = pages, []

    def get(self, url, headers=None, timeout=None):
        self.seen.append((url, headers, timeout))
        page = self.pages[url]
        if isinstance(page, Exception):
            raise page
        return page if isinstance(page, _Resp) else _html(page)


def _html(body, head="", charset="utf-8"):
    page = f"<html><head>{head}</head><body>{body}</body></html>"
    return _Resp(content=page.encode(charset), headers={"Content-Type": f"text/html; charset={charset}"})


@pytest.fixture
def fetch(monkeypatch, caplog):
    """跑真的 fetch_article_bodies，換掉 Session 與時鐘；takes 是每一篇抓取花的秒數，sleeps 記每次停多久。"""
    f = SimpleNamespace(sleeps=[], takes=[], now=900.0)

    def sleep(seconds):
        f.sleeps.append(seconds)
        f.now += f.takes.pop(0) if f.takes else 0

    monkeypatch.setattr(gn.time, "sleep", sleep)
    monkeypatch.setattr(gn.time, "monotonic", lambda: f.now)
    caplog.set_level(logging.INFO)

    def run(pages, links=None, time_limit=120, **kwargs):
        f.session = _PageSession(pages)
        monkeypatch.setattr(gn.requests, "Session", lambda: f.session)
        f.articles = [{"link": u, "title": "標題", "summary": "摘要"} for u in links or pages]
        caplog.clear()
        out = gn.fetch_article_bodies(f.articles, time_limit, **kwargs)
        f.lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("抓內文")]
        return out

    f.run = run
    f.body = lambda page: run({REAL_URL: page})[0][0]
    return f


def test_body_and_page_description_are_both_returned(fetch):
    desc = '<meta property="og:description" content=" 網頁自己的簡介 ">'
    assert fetch.run({REAL_URL: _html(PARAS, head=desc)}) == [(BODY, "網頁自己的簡介")]
    assert fetch.run({REAL_URL: _html("<p>只有一句。</p>", head=desc)}) == [("", "網頁自己的簡介")]
    assert fetch.lines == ["抓內文：1 篇，讀到內文 0、頁面沒有內文 1、失敗 0、沒去抓 0"]


def test_contract_lists_the_dropped_and_the_block_tags():
    assert DROPPED == ["script", "style", "noscript", "nav", "footer", "header", "aside", "form"]
    assert BLOCKS == ["p", "h2", "h3", "li", "div"]


@pytest.mark.parametrize("tag", DROPPED)
def test_text_inside_a_dropped_tag_is_not_body(fetch, tag):
    assert fetch.body(_html(f"<article><{tag}><p>{OTHER}</p></{tag}>{PARAS}</article>")) == BODY


@pytest.mark.parametrize("page", [
    f'<p>{OTHER}</p><div itemprop="articleBody"><p>{OTHER}</p></div><article>{PARAS}</article>',
    f'<p>{OTHER}</p><section itemprop="articleBody">{PARAS}</section>',
    PARAS,
], ids=["article-first", "then-itemprop", "then-body"])
def test_root_is_article_then_item_body_then_the_page_body(fetch, page):
    assert fetch.body(_html(page)) == BODY


def test_page_without_a_body_tag_has_no_body(fetch):
    assert fetch.run({REAL_URL: _Resp(content=b"", headers={})}) == [("", "")]
    assert fetch.lines == ["抓內文：1 篇，讀到內文 0、頁面沒有內文 1、失敗 0、沒去抓 0"]


@pytest.mark.parametrize("tag", BLOCKS)
def test_each_block_tag_is_read_unless_it_wraps_a_paragraph_or_a_div(fetch, tag):
    assert fetch.body(_html(f"<article><{tag}>{KEPT}</{tag}><p>{MORE}</p></article>")) == BODY
    for inner in ("p", "div"):
        wrapped = f"<article><{tag}>{OTHER}<span><{inner}>{KEPT}</{inner}></span></{tag}><p>{MORE}</p></article>"
        assert fetch.body(_html(wrapped)) == BODY, f"{tag} 裡面還有 {inner}，只取裡面那一個"


def test_other_tags_are_not_read_and_a_heading_inside_does_not_hide_a_block(fetch):
    assert fetch.body(_html(f"<article><h1>{OTHER}</h1><span>{OTHER}</span>{PARAS}</article>")) == BODY
    assert fetch.body(_html(f"<article><li><h3>{KEPT}</h3></li><p>{MORE}</p></article>")) == BODY


def test_whitespace_is_collapsed_and_inline_tags_do_not_add_any(fetch):
    page = f"<p>\n  {KEPT[:5]}<b>{KEPT[5:8]}</b>{KEPT[8:]}\n\t</p><p>{MORE[:6]}\n \u3000\xa0{MORE[6:]}</p>"
    assert fetch.body(_html(page)) == f"{KEPT}\n{MORE[:6]} {MORE[6:]}"


def test_paragraph_needs_30_chars_and_a_full_stop_and_repeats_are_dropped(fetch):
    long = "甲" * 99 + "。"
    keeps, short, no_stop = "乙" * 29 + "。", "丙" * 28 + "。", "丁" * 60
    page = "".join(f"<p>{t}</p>" for t in (long, short, no_stop, keeps, long, keeps))
    assert (len(keeps), len(short)) == (30, 29)
    assert fetch.body(_html(page)) == f"{long}\n{keeps}"


@pytest.mark.parametrize("last, kept", [(39, False), (40, True)], ids=["79-chars", "80-chars"])
def test_body_shorter_than_80_chars_counts_as_none(fetch, last, kept):
    first, second = "甲" * 38 + "。", "乙" * (last - 1) + "。"
    body = f"{first}\n{second}"
    assert len(body) == (80 if kept else 79)
    assert fetch.body(_html(f"<p>{first}</p><p>{second}</p>")) == (body if kept else "")
    assert fetch.lines == [f"抓內文：1 篇，讀到內文 {int(kept)}、頁面沒有內文 {int(not kept)}、失敗 0、沒去抓 0"]


@pytest.mark.parametrize("end, kept", [(2_000_000, True), (2_000_001, False)])
def test_page_is_read_up_to_2_000_000_bytes(fetch, end, kept):
    """最後一個句號的末位元組剛好在上限裡就讀得到；多推一個位元組，句號解不出來，那一段就不算。"""
    text = "甲" * 99 + "。"
    page = f"<html><body><!--{{}}--><p>{text}"
    pad = end - len(page.format("").encode("utf-8"))
    raw = page.format("x" * pad).encode("utf-8")
    assert len(raw) == end
    resp = _Resp(content=raw + b"</p></body></html>", headers={"Content-Type": "text/html; charset=utf-8"})
    assert fetch.body(resp) == (text if kept else "")


def test_page_is_decoded_with_its_declared_charset(fetch):
    text = "碁" * 99 + "。"
    page = _html(f"<p>{text}</p>", charset="cp950")
    page.headers = {"Content-Type": "text/html; charset=big5"}
    assert fetch.body(page) == text


def test_pages_are_requested_with_the_shared_agent_and_timeout(fetch):
    fetch.run({REAL_URL: _html(PARAS)})
    ((url, headers, timeout),) = fetch.session.seen
    assert (url, timeout) == (REAL_URL, FETCH_TIMEOUT)
    assert "GaryuNewsBot" in headers["User-Agent"]


def test_gn_link_is_resolved_first_and_the_article_is_not_changed(fetch, monkeypatch):
    monkeypatch.setattr(gn, "resolve_gn_link", lambda s, link: {GN_LINK: REAL_URL}[link])
    out = fetch.run({REAL_URL: _html(PARAS)}, links=[GN_LINK])
    assert out == [(BODY, "")]
    assert [url for url, *_ in fetch.session.seen] == [REAL_URL]
    assert fetch.articles == [{"link": GN_LINK, "title": "標題", "summary": "摘要"}]


def _blocked(status):
    e = RuntimeError(f"{status} Client Error")
    e.response = SimpleNamespace(status_code=status)
    return e


def test_one_failure_leaves_its_line_and_the_next_article_is_still_read(fetch):
    pages = {"https://a.example/1": _html(PARAS), "https://b.example/2": _blocked(403),
             "https://c.example/3": ConnectionError("連不上"), "https://d.example/4": _html(PARAS)}
    assert fetch.run(pages) == [(BODY, ""), ("", ""), ("", ""), (BODY, "")]
    assert fetch.lines == [
        "抓內文失敗：domain=b.example status=403：403 Client Error",
        "抓內文失敗：domain=c.example status=None：連不上",
        "抓內文：4 篇，讀到內文 2、頁面沒有內文 0、失敗 2、沒去抓 0",
    ]
    assert fetch.sleeps == [0.4] * 4, "每一篇之後都停，失敗的與最後一篇也是"


def test_http_error_status_is_a_failure_not_an_empty_page(fetch):
    page = _html(PARAS)
    page.raise_for_status = lambda: (_ for _ in ()).throw(_blocked(404))
    assert fetch.run({REAL_URL: page}) == [("", "")]
    assert fetch.lines[0] == "抓內文失敗：domain=udn.com status=404：404 Client Error"


@pytest.mark.parametrize("resolve, shown", [
    (lambda s, link: None, "Google News 連結還原不了"),
    (lambda s, link: (_ for _ in ()).throw(ConnectionError("連不上")), "連不上"),
], ids=["unresolved", "raises"])
def test_unresolvable_gn_link_is_a_failure_under_the_link_domain(fetch, monkeypatch, resolve, shown):
    monkeypatch.setattr(gn, "resolve_gn_link", resolve)
    assert fetch.run({}, links=[GN_LINK]) == [("", "")]
    assert fetch.session.seen == [] and fetch.sleeps == [0.4]
    assert fetch.lines == [f"抓內文失敗：domain=news.google.com status=None：{shown}",
                           "抓內文：1 篇，讀到內文 0、頁面沒有內文 0、失敗 1、沒去抓 0"]


def test_article_without_a_link_is_a_failure_not_an_unresolved_gn_link(fetch):
    assert fetch.run({"": ValueError("Invalid URL")}, links=[None]) == [("", "")]
    assert fetch.lines[0] == "抓內文失敗：domain= status=None：Invalid URL"


def test_link_that_cannot_be_parsed_is_one_failure_and_the_rest_are_read(fetch):
    """主機名括號不成對時 urlparse 也丟 ValueError，記失敗的那一行不能再丟一次（契約：單篇失敗不丟例外）。"""
    bad = "http://[bad"
    with pytest.raises(ValueError):
        gn.urlparse(bad)
    pages = {"https://a.example/1": _html(PARAS), bad: ValueError("Invalid URL"), "https://c.example/3": _html(PARAS)}
    assert fetch.run(pages) == [(BODY, ""), ("", ""), (BODY, "")]
    assert fetch.lines == ["抓內文失敗：domain= status=None：Invalid URL",
                           "抓內文：3 篇，讀到內文 2、頁面沒有內文 0、失敗 1、沒去抓 0"]


def test_failed_page_behind_a_gn_link_is_logged_under_the_publisher(fetch, monkeypatch):
    monkeypatch.setattr(gn, "resolve_gn_link", lambda s, link: REAL_URL)
    assert fetch.run({REAL_URL: _blocked(403)}, links=[GN_LINK]) == [("", "")]
    assert fetch.lines[0] == "抓內文失敗：domain=udn.com status=403：403 Client Error"


def test_throttle_is_passed_through(fetch):
    fetch.run({REAL_URL: _html(PARAS)}, throttle=1.5)
    assert fetch.sleeps == [1.5]


def test_nothing_more_is_fetched_after_the_time_limit(fetch):
    urls = [f"https://a.example/{i}" for i in range(4)]
    pages = {u: _html(PARAS) for u in urls}
    fetch.takes = [60.0, 60.0, 0.25]
    assert fetch.run(pages) == [(BODY, "")] * 3 + [("", "")], "剛好 120 秒還抓第三篇，過了就停；長度跟輸入一樣"
    assert [url for url, *_ in fetch.session.seen] == urls[:3]
    assert fetch.lines == ["抓內文停止：到了總時間上限 120 秒，剩下 1 篇沒有去抓",
                           "抓內文：4 篇，讀到內文 3、頁面沒有內文 0、失敗 0、沒去抓 1"]
    fetch.takes = [30.5]
    assert fetch.run(pages, time_limit=30) == [(BODY, "")] + [("", "")] * 3
    assert fetch.lines[0] == "抓內文停止：到了總時間上限 30 秒，剩下 3 篇沒有去抓"


def test_every_contract_line_of_fetching_is_printed_and_no_other(fetch):
    fetch.takes = [0, 121.0]
    fetch.run({"https://a.example/1": _html(PARAS), "https://b.example/2": _blocked(403), "https://c.example/3": _html(PARAS)})
    assert missing_and_unknown("src/gn_resolver.py", fetch.lines) == ([], [])
