#!/usr/bin/env python3
"""量測事故現場的定位（spec 021 片 2）：讀存下來的三軸報告（資料庫只讀），抓原文、定位，寫成量測紀錄。
不寫資料庫、不呼叫 Gemini，正式管線不 import 這支（FR-007、FR-013）。
介面：specs/021-accident-site-evidence/contracts/measure-cli.md。"""
import argparse
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from types import SimpleNamespace

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _REPO_ROOT)

import requests  # noqa: E402
from bs4 import BeautifulSoup  # noqa: E402

from src.accident_site import locate, normalize_road, unlocated  # noqa: E402
from src.gn_resolver import _HEADERS, _declared_charset, is_gn_article_link, resolve_gn_link  # noqa: E402
from src.report_review import is_title_only  # noqa: E402

BATCH = 10  # 長的 Google News 連結讓 in.(...) 過長，同 replay_report_review.py
REPORT_COLUMNS = "id,week_start_date,topic_label,source_article_links"
ARTICLE_COLUMNS = "link,title,summary"
DIGEST_MARK = "彙整"
MIN_PARAGRAPH_CHARS = 15  # research R4：<p> 段落 15 字以上
FETCH_SPACING = 1.0  # 秒，每篇間隔（research R4）
TIMEOUT = 20  # 同 11-08 抓原文的探針
REFERENCE_KEYS = ("report_id", "article_id", "link", "level", "roads", "event")
LEVELS = ("intersection", "segment", "none")
VERDICT_WORDS = {"agree": "一致", "wrong": "定錯", "missed": "漏定"}
_TAG = re.compile(r"<[^>]+>")


class MeasureError(Exception):
    pass


def _now():
    return datetime.now(timezone.utc)


def is_gitignored(path) -> bool:
    """git check-ignore 回 0 才算；repo 外的路徑 git 回 128，一樣不算。"""
    r = subprocess.run(["git", "-C", _REPO_ROOT, "check-ignore", "-q", os.path.abspath(path)], capture_output=True)
    return r.returncode == 0


# ── 資料庫（只讀） ──────────────────────────────────────

def _rows(what: str, query) -> list:
    try:
        return query.execute().data or []
    except Exception as e:
        raise MeasureError(f"讀 {what} 失敗：{e}") from e


def fetch_report(client, week: str, topic: str) -> dict:
    rows = _rows("hot_topic_reports", client.table("hot_topic_reports").select(REPORT_COLUMNS)
                 .eq("week_start_date", week).eq("topic_label", topic))
    if not rows:
        raise MeasureError(f"找不到 {week}「{topic}」的報告（hot_topic_reports 沒有這一列）")
    return rows[0]


def fetch_report_by_id(client, report_id: str) -> dict:
    rows = _rows("hot_topic_reports", client.table("hot_topic_reports").select(REPORT_COLUMNS).eq("id", report_id))
    if not rows:
        raise MeasureError(f"找不到報告 {report_id}（hot_topic_reports 沒有這一列）")
    return rows[0]


def source_links(report: dict) -> list:
    return [x["link"] if isinstance(x, dict) else x for x in report.get("source_article_links") or []]


def fetch_articles(client, links: list) -> dict:
    found = {}
    for i in range(0, len(links), BATCH):
        rows = _rows("articles", client.table("articles").select(ARTICLE_COLUMNS).in_("link", links[i:i + BATCH]))
        found.update((r["link"], r) for r in rows)
    missing = [link for link in links if link not in found]
    if missing:
        raise MeasureError(f"{len(missing)} 篇在 articles 查不到（不拿殘缺的清單量）：" + "、".join(missing))
    return found


def is_digest(topic: str) -> bool:
    return DIGEST_MARK in topic


def skip_digest_line(week: str, topic: str) -> str:
    return f"報告：{week}「{topic}」是彙整，不定位（只量三軸）"


# ── 抓原文與快取（research R4） ───────────────────────────────

def cache_path(cache: str, link: str) -> str:
    return os.path.join(cache, "html", hashlib.sha256(link.encode("utf-8")).hexdigest() + ".html")


def body_text(raw: bytes, content_type: str = "") -> str:
    """<p> 段落（15 字以上）接成內文；編碼看 header 或 meta，都沒有才交給 bs4 猜（同 gn_resolver）。"""
    charset = _declared_charset(SimpleNamespace(headers={"Content-Type": content_type}), raw)
    soup = BeautifulSoup(raw.decode(charset, errors="replace") if charset else raw, "html.parser")
    paras = (re.sub(r"\s+", " ", p.get_text("", strip=True)) for p in soup.find_all("p"))
    return "\n".join(p for p in paras if len(p) >= MIN_PARAGRAPH_CHARS)


def fetch_body(session, link: str, cache: str) -> tuple:
    """回 (內文, 失敗原因)；快取命中就不解碼、不抓、不等。只有抓成功的頁面才寫進快取。"""
    path = cache_path(cache, link)
    if os.path.exists(path):
        with open(path, "rb") as f:
            return body_text(f.read()), None
    try:
        url = link
        if is_gn_article_link(link):
            url = resolve_gn_link(session, link)
            if not url:
                return None, "gn_decode_failed"
        resp = session.get(url, headers=_HEADERS, timeout=TIMEOUT)
        if resp.status_code >= 400:
            return None, f"http_{resp.status_code}"
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(resp.content)
        return body_text(resp.content, resp.headers.get("Content-Type", "")), None
    except requests.HTTPError as e:
        status = getattr(e.response, "status_code", None)
        return None, f"http_{status}" if status else "fetch_error"
    except Exception:
        return None, "fetch_error"
    finally:
        time.sleep(FETCH_SPACING)


def locate_article(session, cache: str, report_id: str, i: int, article: dict) -> dict:
    body, failure = fetch_body(session, article["link"], cache)
    fallback = None
    if failure is None and body:
        loc = locate(body)
    else:
        fallback = failure or "empty_body"
        print(f"定位：{report_id} [{i}] 退回標題＋摘要：{fallback}")
        title, summary = article.get("title") or "", article.get("summary") or ""
        if is_title_only(title, summary):
            loc = unlocated("title_only", "title_summary")
        else:
            loc = locate(title + "\n" + html.unescape(_TAG.sub("", summary)), source="title_summary")
    loc["fallback_reason"] = fallback
    if loc["level"] == "none":
        print(f"定位：{report_id} [{i}] 定位不到：{loc['reason']}")
    return loc


# ── 兩種模式 ─────────────────────────────────────────

def parse_reports(spec: str) -> list:
    out = []
    for item in spec.split(","):
        week, sep, topic = item.strip().partition(":")
        if not sep or not week or not topic:
            raise MeasureError(f"--reports 的「{item}」不是 <週次:主題>")
        out.append((week, topic))
    return out


def measure_reports(client, session, cache: str, spec: str) -> tuple:
    records, report_ids = [], []
    for week, topic in parse_reports(spec):
        if is_digest(topic):
            print(skip_digest_line(week, topic))
            continue
        report = fetch_report(client, week, topic)
        links = source_links(report)
        articles = fetch_articles(client, links)
        report_ids.append(report["id"])
        for i, link in enumerate(links, 1):
            records.append({"report_id": report["id"], "article_id": i, "event": None, "link": link,
                            "location": locate_article(session, cache, report["id"], i, articles[link])})
    return records, report_ids


def load_reference(path: str) -> list:
    try:
        with open(path, encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError) as e:
        raise MeasureError(f"讀不了參考集 {path}：{e}") from e
    for n, row in enumerate(rows, 1):
        missing = [k for k in REFERENCE_KEYS if k not in row]
        if missing:
            raise MeasureError(f"參考集第 {n} 筆缺 {'、'.join(missing)}")
    return rows


def measure_reference(client, session, cache: str, path: str) -> tuple:
    rows, reports, wanted = load_reference(path), {}, []
    for row in rows:
        rid, i = row["report_id"], row["article_id"]
        if rid not in reports:
            reports[rid] = fetch_report_by_id(client, rid)
            if is_digest(reports[rid]["topic_label"]):
                print(skip_digest_line(reports[rid]["week_start_date"], reports[rid]["topic_label"]))
        if is_digest(reports[rid]["topic_label"]):
            continue
        links = source_links(reports[rid])
        if not 1 <= i <= len(links) or links[i - 1] != row["link"]:
            raise MeasureError(f"參考集的 {rid} [{i}] 跟報告的 source_article_links 對不上（連結不同或沒有這一篇）")
        wanted.append(row)
    articles = fetch_articles(client, [row["link"] for row in wanted])
    records = [{"report_id": row["report_id"], "article_id": row["article_id"], "event": row["event"], "link": row["link"],
                "expected": {"level": row["level"], "roads": row["roads"]},
                "location": locate_article(session, cache, row["report_id"], row["article_id"], articles[row["link"]])}
               for row in wanted]
    return records, [rid for rid, report in reports.items() if not is_digest(report["topic_label"])]


# ── 對照、彙總、輸出 ─────────────────────────────────────

def agree(expected: dict, got: dict) -> bool:
    """層級相同，而且兩邊都定位不到、或正規化後的路名集合相同（不看順序；已定 2026-12-05）。"""
    if expected["level"] != got["level"]:
        return False
    if expected["level"] == "none":
        return True
    return {normalize_road(r) for r in expected["roads"]} == {normalize_road(r) for r in got["roads"]}


def verdict(expected: dict, got: dict) -> str:
    if agree(expected, got):
        return "agree"
    return "missed" if got["level"] == "none" else "wrong"


def accidents_of(records: list) -> list:
    """--reports 每篇一筆；--reference 同一個 event 併成一件，地點取第一篇路口，沒有就第一篇路段，再沒有就第一篇。"""
    groups = {}
    for n, r in enumerate(records):
        groups.setdefault(r["event"] if r["event"] is not None else ("article", n), []).append(r)
    out = []
    for group in groups.values():
        if len({r["report_id"] for r in group}) > 1:
            raise MeasureError(f"event {group[0]['event']} 跨了不只一份報告，一件事故只能屬於一份報告")
        loc = next((r["location"] for level in LEVELS for r in group if r["location"]["level"] == level))
        out.append({"report_id": group[0]["report_id"], "article_ids": [r["article_id"] for r in group],
                    "event": group[0]["event"], "links": [r["link"] for r in group], "location": loc})
    return out


def summary_line(records: list, by_event: bool) -> str:
    n = {level: sum(r["location"]["level"] == level for r in records) for level in LEVELS}
    head = (f"事故 {len({r['event'] for r in records})} 件、{len(records)} 篇" if by_event
            else f"{len(records)} 篇（不判事故）")
    return (f"量測完成：{head}；路口 {n['intersection']}、路段 {n['segment']}、定位不到 {n['none']}；"
            "不比對（沒給 --police）")


def build_result(records: list, report_ids: list, started: datetime, by_event: bool) -> dict:
    result = {"run": {"started_at": started.isoformat(), "reports": report_ids, "police": {}},
              "accidents": accidents_of(records),
              "summary": {"located": {level: sum(r["location"]["level"] == level for r in records) for level in LEVELS},
                          "match": {}}}
    if by_event:
        table = [{"report_id": r["report_id"], "article_id": r["article_id"], "event": r["event"],
                  "expected": r["expected"], "got": r["location"], "agree": agree(r["expected"], r["location"])}
                 for r in records]
        result["reference"] = table
        counts = {"agree": 0, "wrong": 0, "missed": 0}
        for row in table:
            counts[verdict(row["expected"], row["got"])] += 1
        result["summary"]["reference"] = counts
    return result


def _roads(loc: dict) -> str:
    return "、".join(loc["roads"]) or "—"


def render_md(result: dict, line: str) -> str:
    lines = [f"# 事故現場定位量測（{result['run']['started_at']}）", "", f"- 報告：{'、'.join(result['run']['reports'])}",
             "", "| 報告 id | [i] | event | 層級 | 路名 | 來源 | 原因 | 退回原因 | 依據 |", "|---|---|---|---|---|---|---|---|---|"]
    for a in result["accidents"]:
        loc = a["location"]
        lines.append(f"| {a['report_id']} | {a['article_ids']} | {a['event'] or '—'} | {loc['level']} | {_roads(loc)} "
                     f"| {loc['source']} | {loc['reason'] or '—'} | {loc['fallback_reason'] or '—'} | {loc['quote'] or '—'} |")
    if "reference" in result:
        lines += ["", "## 對照參考集", "", "| 報告 id | [i] | event | 參考 | 系統 | 判定 |", "|---|---|---|---|---|---|"]
        for r in result["reference"]:
            exp, got = r["expected"], r["got"]
            lines.append(f"| {r['report_id']} | {r['article_id']} | {r['event']} | {exp['level']} {_roads(exp)} "
                         f"| {got['level']} {_roads(got)} | {VERDICT_WORDS[verdict(exp, got)]} |")
    return "\n".join(lines + ["", line]) + "\n"


def write_outputs(out_dir: str, stem: str, result: dict, line: str) -> tuple:
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.join(out_dir, stem)
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    with open(base + ".md", "w", encoding="utf-8") as f:
        f.write(render_md(result, line))
    return base + ".json", base + ".md"


def measure(args) -> tuple:
    from src.storage import _get_client

    try:
        client = _get_client()
    except RuntimeError as e:
        raise MeasureError(str(e)) from e
    started, session = _now(), requests.Session()
    if args.reports:
        records, report_ids = measure_reports(client, session, args.cache, args.reports)
    else:
        records, report_ids = measure_reference(client, session, args.cache, args.reference)
    by_event = args.reference is not None
    result, line = build_result(records, report_ids, started, by_event), summary_line(records, by_event)
    return write_outputs(args.out, started.strftime("measure-%Y%m%dT%H%M%SZ"), result, line), line


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--reports", help="要量的報告：<週次:主題>[,…]，例 2026-09-28:機車事故 · UDN；每篇都定位，不判事故")
    which.add_argument("--reference", help="SC-002 的參考集 JSON：只量它列出的篇，逐篇對照")
    parser.add_argument("--cache", required=True, help="原文 HTML 的快取目錄，要在 gitignored 的路徑底下")
    parser.add_argument("--out", required=True, help="輸出目錄：measure-<時間>.json 與同名 .md，要在 gitignored 的路徑底下")
    args = parser.parse_args(argv)

    if not is_gitignored(args.cache):
        print(f"[量測] --cache {args.cache} 不在 gitignored 的路徑底下，拒跑：快取的是新聞原文，不能進 repo", file=sys.stderr)
        return 1
    if not is_gitignored(args.out):
        print(f"[量測] --out {args.out} 不在 gitignored 的路徑底下，拒跑：輸出帶新聞原句，不能進 repo", file=sys.stderr)
        return 1
    from dotenv import load_dotenv
    load_dotenv(os.path.join(_REPO_ROOT, ".env"))
    try:
        (json_path, md_path), line = measure(args)
    except MeasureError as e:
        print(f"[量測] {e}", file=sys.stderr)
        return 1
    print(f"輸出：{json_path}、{md_path}")
    print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
