#!/usr/bin/env python3
"""量測事故現場的定位與警方紀錄的比對（spec 021 片 2、片 3）：讀存下來的三軸報告（資料庫只讀），抓原文、定位、比對。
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

from src.accident_site import (DATE_REASONS, POLICE_DATASETS, PoliceRefused, accident_facts, compare,  # noqa: E402
                               locate, mismatch_kind, normalize_road, place_has, read_police, unlocated)
from src.gn_resolver import _HEADERS, _declared_charset, is_gn_article_link, resolve_gn_link  # noqa: E402
from src.report_review import is_title_only  # noqa: E402

BATCH = 10  # 長的 Google News 連結讓 in.(...) 過長，同 replay_report_review.py
REPORT_COLUMNS = "id,week_start_date,topic_label,source_article_links"
ARTICLE_COLUMNS = "link,title,summary,published"
DIGEST_MARK = "彙整"
MIN_PARAGRAPH_CHARS = 15  # research R4：<p> 段落 15 字以上
FETCH_SPACING = 1.0  # 秒，每篇間隔（research R4）
TIMEOUT = 20  # 同 11-08 抓原文的探針
REFERENCE_KEYS = ("report_id", "article_id", "link", "level", "roads", "event")
LEVELS = ("intersection", "segment", "none")
VERDICT_WORDS = {"agree": "一致", "wrong": "定錯", "missed": "漏定"}
MATCH_KEYS = ("matched", "mismatched", "mismatched_differs", "mismatched_unknown_only", "multiple", "no_record")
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


def locate_article(session, cache: str, report_id: str, i: int, article: dict) -> tuple:
    """回 (地點, 定位用的文字)；文字只留在記憶體裡給比對抽日期、車種、死傷，不寫進輸出。"""
    body, failure = fetch_body(session, article["link"], cache)
    fallback = None
    if failure is None and body:
        text = body
        loc = locate(text)
    else:
        fallback = failure or "empty_body"
        print(f"定位：{report_id} [{i}] 退回標題＋摘要：{fallback}")
        title, summary = article.get("title") or "", article.get("summary") or ""
        text = title + "\n" + html.unescape(_TAG.sub("", summary))
        if is_title_only(title, summary):
            loc = unlocated("title_only", "title_summary")
        else:
            loc = locate(text, source="title_summary")
    loc["fallback_reason"] = fallback
    if loc["level"] == "none":
        print(f"定位：{report_id} [{i}] 定位不到：{loc['reason']}")
    return loc, text


def record(report_id: str, i: int, event, link: str, located: tuple, article: dict) -> dict:
    loc, text = located
    return {"report_id": report_id, "article_id": i, "event": event, "link": link, "location": loc, "text": text,
            "published": article.get("published")}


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
            located = locate_article(session, cache, report["id"], i, articles[link])
            records.append(record(report["id"], i, None, link, located, articles[link]))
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
    records = []
    for row in wanted:
        article = articles[row["link"]]
        located = locate_article(session, cache, row["report_id"], row["article_id"], article)
        records.append({**record(row["report_id"], row["article_id"], row["event"], row["link"], located, article),
                        "expected": {"level": row["level"], "roads": row["roads"]}})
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


def accidents_of(records: list, facts: bool = False) -> list:
    """--reports 每篇一筆；--reference 同一個 event 併成一件，地點（與 facts 時的日期、車種、死傷）都取 [i] 順序
    第一篇定位得到的那篇，都定位不到取第一篇，不混篇（已定 2026-12-06）。"""
    groups = {}
    for n, r in enumerate(records):
        groups.setdefault(r["event"] if r["event"] is not None else ("article", n), []).append(r)
    out = []
    for group in groups.values():
        if len({r["report_id"] for r in group}) > 1:
            raise MeasureError(f"event {group[0]['event']} 跨了不只一份報告，一件事故只能屬於一份報告")
        by_index = sorted(group, key=lambda r: r["article_id"])
        first = next((r for r in by_index if r["location"]["level"] != "none"), by_index[0])
        acc = {"report_id": group[0]["report_id"], "article_ids": [r["article_id"] for r in group],
               "event": group[0]["event"], "links": [r["link"] for r in group], "location": first["location"]}
        if facts:
            acc.update(accident_facts(first["text"], first["location"]["quote"], first["published"],
                                      source=first["location"]["source"]))
        out.append(acc)
    return out


# ── 警政署資料（片 3） ────────────────────────────────────────

def parse_police(items) -> dict:
    out = {}
    for item in items or []:
        name, sep, path = item.partition("=")
        if not sep or name not in POLICE_DATASETS or not path:
            raise MeasureError(f"--police 的「{item}」不是 <資料集>=<檔或目錄>（資料集：{'、'.join(POLICE_DATASETS)}）")
        if name in out:
            raise MeasureError(f"--police 的 {name} 給了兩次")
        out[name] = path
    return out


def _ids(acc: dict) -> str:
    return ",".join(str(i) for i in acc["article_ids"])


def match_detail(acc: dict, match: dict, data: dict) -> str:
    if match["status"] == "no_record":
        return f"事故日期 {acc['date']} 晚於資料最新的 {data['latest']}"
    if match["checks"] == {"date": "unknown"}:
        if acc["date"] is not None:
            return f"事故日期 {acc['date']} 早於資料最早的 {data['earliest']}"
        return f"date=unknown（{DATE_REASONS[acc['date_reason']]}）"
    detail = "、".join(f"{k}={v}" for k, v in match["checks"].items())
    if match["status"] != "multiple":
        return detail
    # multiple 只剩 1 件，只會是那件併件時死傷或肇因不一致（已定 2026-12-06）
    return detail + f"；候選 {match['candidates']} 件" + ("，併件不一致" if match["candidates"] == 1 else "")


def police_lines(name: str, data: dict) -> list:
    """讀進來的那份資料：期別與件數，加上略過的說明檔、頁尾與併件不一致的件（有才印）。"""
    out = [f"警方資料：{name} {data['period']}，{data['rows']} 列併成 {data['events']} 件"]
    out += [f"警方資料：{name} 略過說明檔 {f}" for f in data["skipped"]]
    if data["footers"]:
        out.append(f"警方資料：{name} 略過 {data['footers']} 列頁尾")
    if data["conflicts"]:
        out.append(f"警方資料：{name} {data['conflicts']} 件併件時死傷或肇因不一致，取第一列")
    return out


def compare_police(accidents: list, police: dict) -> tuple:
    """每份資料讀一次、逐件比對定位到路口的事故（路段不比對，已定 2026-12-06）；讀不了的那份印原因、不接，其他照常（FR-012）。
    回 (run.police, summary.match, 不比對的路段件數)。"""
    located = [a for a in accidents if a["location"]["level"] == "intersection"]
    for a in accidents:
        a["matches"] = []
    segments = [a for a in accidents if a["location"]["level"] == "segment"]
    for a in segments:
        a["match_skipped"] = "segment"
        print(f"比對：{a['report_id']} [{_ids(a)}] 路段不比對：{_roads(a['location'])}")
    run, summary = {}, {}
    for name in (n for n in POLICE_DATASETS if n in police):
        try:
            data = read_police(name, police[name], keep=lambda place: any(place_has(place, a["location"]) for a in located))
        except PoliceRefused as e:
            print(f"警方資料：{name} 不讀：{e}")
            run[name] = {"refused": str(e)}
            continue
        print("\n".join(police_lines(name, data)))
        run[name] = {k: data[k] for k in ("period", "rows", "events")}
        counts = dict.fromkeys(MATCH_KEYS, 0)
        for a in located:
            match = compare(a, data)
            a["matches"].append(match)
            counts[match["status"]] += 1
            if match["status"] == "mismatched":
                counts[mismatch_kind(match)] += 1
            print(f"比對：{a['report_id']} [{_ids(a)}] {name} {match['status']}：{match_detail(a, match, data)}")
        summary[name] = counts
    return run, summary, len(segments)


def summary_line(records: list, by_event: bool, match=None) -> str:
    """比對那一半是所有資料集加起來的件次（一件事故對一份資料算一次）；分資料集的數在 summary.match。"""
    n = {level: sum(r["location"]["level"] == level for r in records) for level in LEVELS}
    head = (f"事故 {len({r['event'] for r in records})} 件、{len(records)} 篇" if by_event
            else f"{len(records)} 篇（不判事故）")
    tail = "不比對（沒給 --police）"
    if match is not None:
        t = {k: sum(c[k] for c in match.values()) for k in MATCH_KEYS}
        tail = (f"對上 {t['matched']}、對不上 {t['mismatched']}（有欄位不符 {t['mismatched_differs']}、"
                f"只有欄位未知 {t['mismatched_unknown_only']}）、找到多件 {t['multiple']}、尚無紀錄 {t['no_record']}")
    return f"量測完成：{head}；路口 {n['intersection']}、路段 {n['segment']}、定位不到 {n['none']}；{tail}"


def build_result(records: list, accidents: list, report_ids: list, started: datetime, by_event: bool) -> dict:
    result = {"run": {"started_at": started.isoformat(), "reports": report_ids, "police": {}},
              "accidents": accidents,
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
    if result["run"]["police"]:
        lines += ["", "## 比對", "", "| 報告 id | [i] | 資料集 | 狀態 | 逐項 | 候選 |", "|---|---|---|---|---|---|"]
        for a in (a for a in result["accidents"] if a.get("matches")):
            for mt in a["matches"]:
                checks = "、".join(f"{k}={v}" for k, v in mt["checks"].items()) or "—"
                lines.append(f"| {a['report_id']} | [{_ids(a)}] | {mt['dataset']} | {mt['status']} | {checks} "
                             f"| {mt['candidates']} |")
    return "\n".join(lines + ["", line]) + "\n"


def write_outputs(out_dir: str, stem: str, result: dict, line: str) -> tuple:
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.join(out_dir, stem)
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    with open(base + ".md", "w", encoding="utf-8") as f:
        f.write(render_md(result, line))
    return base + ".json", base + ".md"


def measure(args, police: dict) -> tuple:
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
    result = build_result(records, accidents_of(records, facts=bool(police)), report_ids, started, by_event)
    match = None
    if police:
        result["run"]["police"], match, segments = compare_police(result["accidents"], police)
        result["summary"]["match"] = match
        result["summary"]["match_skipped"] = {"segment": segments}
    line = summary_line(records, by_event, match)
    return write_outputs(args.out, started.strftime("measure-%Y%m%dT%H%M%SZ"), result, line), line


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--reports", help="要量的報告：<週次:主題>[,…]，例 2026-09-28:機車事故 · UDN；每篇都定位，不判事故")
    which.add_argument("--reference", help="SC-002 的參考集 JSON：只量它列出的篇，逐篇對照")
    parser.add_argument("--police", action="append", metavar="<資料集>=<檔或目錄>",
                        help=f"警政署資料（{'、'.join(POLICE_DATASETS)}），CSV、ZIP 或目錄，每個資料集給一次；沒給就只定位")
    parser.add_argument("--cache", required=True, help="原文 HTML 的快取目錄，要在 gitignored 的路徑底下")
    parser.add_argument("--out", required=True, help="輸出目錄：measure-<時間>.json 與同名 .md，要在 gitignored 的路徑底下")
    args = parser.parse_args(argv)

    if not is_gitignored(args.cache):
        print(f"[量測] --cache {args.cache} 不在 gitignored 的路徑底下，拒跑：快取的是新聞原文，不能進 repo", file=sys.stderr)
        return 1
    if not is_gitignored(args.out):
        print(f"[量測] --out {args.out} 不在 gitignored 的路徑底下，拒跑：輸出帶新聞原句，不能進 repo", file=sys.stderr)
        return 1
    try:
        police = parse_police(args.police)
    except MeasureError as e:
        print(f"[量測] {e}", file=sys.stderr)
        return 1
    from dotenv import load_dotenv
    load_dotenv(os.path.join(_REPO_ROOT, ".env"))
    try:
        (json_path, md_path), line = measure(args, police)
    except MeasureError as e:
        print(f"[量測] {e}", file=sys.stderr)
        return 1
    print(f"輸出：{json_path}、{md_path}")
    print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
