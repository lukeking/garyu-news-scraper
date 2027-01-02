"""
gn_resolver.py
Google News RSS 連結還原與內容充實。

Google News 的 RSS <link> 是 news.google.com/rss/articles/<id> 轉址頁，
2024 年中後 id 不再內嵌原始 URL（base64 直解已失效），需要：
  1. GET 轉址頁，取出 c-wiz 節點的 data-n-a-{id,ts,sg} 三個參數
  2. POST 內部 API /_/DotsSplashUi/data/batchexecute（garturlreq）換回原始 URL
這是無文件的內部 API，Google 改版即斷；斷掉時 per-item fail-soft，
文章保持原樣（GN 連結＋標題式摘要），等同回到未充實前的現狀。

還原後順路抓 publisher 頁的 og:description / og:image 充實 summary 與 image。
"""

import codecs
import json
import logging
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from bs4.dammit import EncodingDetector

from src.collector import HEADERS as _COLLECTOR_HEADERS

logger = logging.getLogger(__name__)

# 跟 collector 抓 HTML 同一個正式 UA（憲章 IV）。2026-11-10 本機量測：換掉瀏覽器 UA 後，
# GN 還原與 og 取得在 14 個網域上三輪結果相同。
_HEADERS = {"User-Agent": _COLLECTOR_HEADERS["User-Agent"], "Accept-Language": "zh-TW,zh;q=0.9"}

_BATCH_URL = "https://news.google.com/_/DotsSplashUi/data/batchexecute"
_GN_LINK_RE = re.compile(r"^https?://news\.google\.com/(?:rss/)?articles/")
_PARAM_RES = {
    "id": re.compile(r'data-n-a-id="([^"]+)"'),
    "ts": re.compile(r'data-n-a-ts="([^"]+)"'),
    "sg": re.compile(r'data-n-a-sg="([^"]+)"'),
}

_TIMEOUT = (5, 10)  # (connect, read)
_MIN_SUMMARY_LEN = 40  # og:description 短於此視為無充實價值


def is_gn_article_link(url: str) -> bool:
    return bool(_GN_LINK_RE.match(url or ""))


def _parse_batch_response(text: str):
    """batchexecute 回應是 )]}' 開頭的多行 chunk；找 Fbv4je 那行取出原始 URL。"""
    for line in text.splitlines():
        if "Fbv4je" not in line:
            continue
        try:
            outer = json.loads(line)
            payload = json.loads(outer[0][2])
            url = payload[1]
        except (ValueError, IndexError, TypeError, KeyError):
            return None
        if isinstance(url, str) and url.startswith("http") and "news.google.com" not in url:
            return url
    return None


def resolve_gn_link(session: requests.Session, link: str) -> str | None:
    """GN 轉址連結 → publisher 原始 URL；任何一步失敗回 None。"""
    resp = session.get(link, headers=_HEADERS, timeout=_TIMEOUT)
    resp.raise_for_status()
    params = {}
    for key, pat in _PARAM_RES.items():
        m = pat.search(resp.text)
        if not m:
            logger.debug("GN decode 參數 %s 缺失：%s", key, link[:80])
            return None
        params[key] = m.group(1)

    inner = json.dumps([
        "garturlreq",
        [["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1, None, None,
          None, None, None, 0, 1], "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0],
        params["id"], int(params["ts"]), params["sg"],
    ], separators=(",", ":"))
    freq = json.dumps([[["Fbv4je", inner, None, "generic"]]], separators=(",", ":"))
    resp = session.post(
        _BATCH_URL,
        data={"f.req": freq},
        headers={**_HEADERS,
                 "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
        timeout=_TIMEOUT,
    )
    resp.raise_for_status()
    return _parse_batch_response(resp.text)


# 瀏覽器把這些標籤當成超集解（WHATWG）；照 Python 字面解，超集才有的字（例 big5 的「碁」）會壞（#212 review N3）
_BROWSER_SUPERSETS = {"big5": "cp950", "shift_jis": "cp932", "gb2312": "gb18030", "gbk": "gb18030"}


def _declared_charset(resp, raw: bytes) -> str | None:
    """header 或 meta 宣告的編碼；沒有或不認得回 None，才交給 bs4 偵測（GNS-20261108-b6c：
    宣告 utf-8 但截斷處不合法時，偵測曾猜成 PT154／cp866）。"""
    m = re.search(r"charset=[\"']?([\w-]+)", resp.headers.get("Content-Type", ""), re.I)
    name = m.group(1) if m else EncodingDetector.find_declared_encoding(raw, is_html=True)
    try:
        name = codecs.lookup(name).name if name else None
    except LookupError:
        return None
    return _BROWSER_SUPERSETS.get(name, name)


def _jsonld_article_dates(soup: BeautifulSoup) -> list[str]:
    """JSON-LD 頂層（含 @graph）裡 @type 是 *Article 的 datePublished；巢狀的相關文章不算（#212 review N1）。"""
    dates = []
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(script.get_text())
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data]
        items += [g for d in items if isinstance(d, dict) for g in (d.get("@graph") or [])]
        for d in items:
            types = d.get("@type") if isinstance(d, dict) else None
            types = [types] if isinstance(types, str) else (types or [])
            if any(str(t).endswith("Article") for t in types) and isinstance(d.get("datePublished"), str):
                dates.append(d["datePublished"])
    return dates


def _page_published(soup: BeautifulSoup) -> str:
    """媒體頁的刊出時間：article:published_time，沒有就 JSON-LD 的 datePublished；換成 UTC ISO，沒時區的不猜，讀不到回 ""。"""
    tag = (soup.find("meta", attrs={"property": "article:published_time"})
           or soup.find("meta", attrs={"name": "article:published_time"}))
    raws = [tag.get("content") or ""] if tag else []
    raws += _jsonld_article_dates(soup)
    for raw in raws:
        try:
            dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        except ValueError:
            continue
        if dt.tzinfo is not None:
            return dt.astimezone(timezone.utc).isoformat()
    return ""


def _page_soup(resp, max_bytes: int) -> BeautifulSoup:
    """頁面的前 max_bytes 個位元組，照宣告的編碼解開。"""
    raw = resp.content[:max_bytes]
    charset = _declared_charset(resp, raw)
    return BeautifulSoup(raw.decode(charset, errors="replace") if charset else raw, "html.parser")


def _og(soup: BeautifulSoup, prop: str) -> str:
    tag = (soup.find("meta", attrs={"property": prop})
           or soup.find("meta", attrs={"name": prop}))
    return (tag.get("content") or "").strip() if tag else ""


def fetch_og_meta(session: requests.Session, url: str) -> tuple[str, str, str]:
    """publisher 頁的 (og:description, og:image, 刊出時間 UTC ISO)；抓不到的欄位回空字串。"""
    resp = session.get(url, headers=_HEADERS, timeout=_TIMEOUT)
    resp.raise_for_status()
    soup = _page_soup(resp, 400_000)
    return _og(soup, "og:description"), _og(soup, "og:image"), _page_published(soup)


def _record_error_domain(stats: dict, domain: str, status) -> None:
    """Record a failing domain→HTTP status, preferring a real status over None so a
    later transient error (no .response) can't clobber an earlier 403 for the same
    publisher. Set membership (which domains failed) is preserved either way — this
    is the block-list-expansion signal the daily runner watches. See specs/BACKLOG.md.
    """
    if stats["error_domains"].get(domain) is None:
        stats["error_domains"][domain] = status


def enrich_articles(articles: list, throttle: float = 0.4) -> dict:
    """就地充實 GN 來源的文章：link 換成 publisher URL、summary 換成
    og:description（僅當 ≥_MIN_SUMMARY_LEN 字且非標題複讀）、image 補 og:image。
    非 GN 連結不動。單篇任何失敗只記 log、保留原欄位。

    回傳統計 dict（gn_total/resolved/summary_filled/image_filled/errors），
    供 pipeline log 與 eval harness 共用。
    """
    stats = {"gn_total": 0, "resolved": 0, "summary_filled": 0,
             "image_filled": 0, "errors": 0, "error_domains": {}, "published_from_page": 0}
    session = requests.Session()
    for a in articles:
        link = (a.get("link") or "").strip()
        if not is_gn_article_link(link):
            continue
        stats["gn_total"] += 1
        real_url = ""
        try:
            real_url = resolve_gn_link(session, link)
            if not real_url:
                stats["errors"] += 1
                # Non-exception resolve failure = GN decode/API breakage, not a
                # publisher block. Record it under the GN domain so a total resolve
                # outage surfaces in 失敗網域 rather than an empty list that would
                # read as "nothing blocked". See specs/BACKLOG.md.
                _record_error_domain(stats, urlparse(link).netloc, None)
                continue
            a["link"] = real_url
            stats["resolved"] += 1

            desc, image, published = fetch_og_meta(session, real_url)
            if published:
                a["published"] = published
                stats["published_from_page"] += 1
            title = (a.get("title") or "").strip()
            if len(desc) >= _MIN_SUMMARY_LEN and desc != title:
                a["summary"] = desc
                stats["summary_filled"] += 1
            if image.startswith("http") and not (a.get("image") or "").strip():
                a["image"] = image
                stats["image_filled"] += 1
        except Exception as e:
            stats["errors"] += 1
            # Record the *publisher* domain (not the news.google.com link) and the
            # HTTP status. When the daily runner hits these domains 7x/week, this is
            # the only way to see WHICH domain blocks us — the block-list expanding
            # into native media (ltn/cna/udn/chinatimes) is the reopen trigger for
            # the body-fetch decision. See specs/BACKLOG.md.
            domain = urlparse(real_url).netloc or urlparse(link).netloc
            status = getattr(getattr(e, "response", None), "status_code", None)
            _record_error_domain(stats, domain, status)
            logger.warning("GN 充實失敗（保留原欄位）：domain=%s status=%s：%s",
                           domain, status, e)
        finally:
            time.sleep(throttle)

    if stats["gn_total"]:
        blocked = (f"（失敗網域：{', '.join(sorted(stats['error_domains']))}）"
                   if stats["error_domains"] else "")
        logger.info(
            "GN 充實：%d 篇中 %d 還原連結、%d 補摘要、%d 補圖、%d 用媒體頁日期、%d 失敗%s",
            stats["gn_total"], stats["resolved"], stats["summary_filled"],
            stats["image_filled"], stats["published_from_page"], stats["errors"], blocked,
        )
    return stats


# ── 收錄判斷用的內文（spec 022，contracts/relevance-judge.md「抓內文」）────────────────

_BODY_PAGE_BYTES = 2_000_000
_BODY_DROPPED_TAGS = ("script", "style", "noscript", "nav", "footer", "header", "aside", "form")
_BODY_BLOCK_TAGS = ("p", "h2", "h3", "li", "div")
_BODY_MIN_PARAGRAPH = 30
_BODY_MIN_CHARS = 80


def _page_body(soup: BeautifulSoup) -> str:
    """頁面的內文，段落用換行接起來；不到 _BODY_MIN_CHARS 字當沒有，回 ""。會改動傳入的 soup。"""
    for tag in soup(_BODY_DROPPED_TAGS):
        tag.decompose()
    root = soup.find("article") or soup.find(attrs={"itemprop": "articleBody"}) or soup.body
    if root is None:
        return ""
    paragraphs = []
    for block in root.find_all(_BODY_BLOCK_TAGS):
        if block.find(("p", "div")):
            continue
        text = " ".join(block.get_text().split())
        if len(text) >= _BODY_MIN_PARAGRAPH and "。" in text and text not in paragraphs:
            paragraphs.append(text)
    body = "\n".join(paragraphs)
    return body if len(body) >= _BODY_MIN_CHARS else ""


def _fetch_body(session: requests.Session, url: str) -> tuple[str, str]:
    """publisher 頁的 (內文, og:description)；沒有的是空字串。"""
    resp = session.get(url, headers=_HEADERS, timeout=_TIMEOUT)
    resp.raise_for_status()
    soup = _page_soup(resp, _BODY_PAGE_BYTES)
    description = _og(soup, "og:description")
    return _page_body(soup), description


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc
    except ValueError:  # 例：主機名括號不成對
        return ""


def fetch_article_bodies(articles: list, time_limit: float, throttle: float = 0.4) -> list:
    """每篇的 (內文, 網頁自己的簡介)，跟 articles 等長、同順序，沒有的是空字串；不改傳入的文章。
    單篇失敗只記 log；開始之後過了 time_limit 秒，剩下的不去抓。"""
    session = requests.Session()
    started = time.monotonic()
    pages, failed = [], 0
    for a in articles:
        if time.monotonic() - started > time_limit:
            logger.warning("抓內文停止：到了總時間上限 %s 秒，剩下 %d 篇沒有去抓", time_limit, len(articles) - len(pages))
            break
        link = url = (a.get("link") or "").strip()
        page = ("", "")
        try:
            if is_gn_article_link(link):
                url = resolve_gn_link(session, link)
                if not url:
                    raise ValueError("Google News 連結還原不了")
            page = _fetch_body(session, url)
        except Exception as e:
            failed += 1
            status = getattr(getattr(e, "response", None), "status_code", None)
            logger.warning("抓內文失敗：domain=%s status=%s：%s", _domain(url or link), status, e)
        finally:
            time.sleep(throttle)
        pages.append(page)
    read = sum(1 for body, _ in pages if body)
    skipped = len(articles) - len(pages)
    logger.info("抓內文：%d 篇，讀到內文 %d、頁面沒有內文 %d、失敗 %d、沒去抓 %d",
                len(articles), read, len(pages) - read - failed, failed, skipped)
    return pages + [("", "")] * skipped
