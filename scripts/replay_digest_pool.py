#!/usr/bin/env python3
"""Replay a shipped weekly run's category-digest pool from its Actions log (spec 013).

Why this exists: after a weekly run publishes a digest it CONSUMES the pool
(`hot_topic_analyzed=True`), so the obvious replay — query the buffer and re-run
`select_digest_pool` — returns zero rows once the run has happened. The pool's
membership survives only in the run's own log, in the two
`PATCH .../articles?link=in.(...)` calls that marked it. This script reconstructs
the pool from those links, re-reads the rows from the database, and re-runs the
real selection function over them.

It reports the SC-001 numbers **with the pool as denominator** (`pool_all`), which
is the denominator the spec's anchor values use (08-10: distinct 3→9, largest
75.7%→60.9%, remainder-after-largest 9→18). The published report's source list is
a DIFFERENT denominator and is not comparable — on the 2026-08-17 run the pool gave
distinct 13 / largest 29.1% while the published 25 gave distinct 10 / largest 20.0%.

Self-check: the reconstructed per-category composition is printed so it can be
compared against the log's own `池組成` line. Only the `PATCH` calls between the
digest's `正在彙整：<category> · 彙整（` line and its `digest[<category>] consumed=`
line are read: regular hot topics publish earlier in the run with the same `PATCH`
shape and would inflate the pool. A missing anchor or an empty window exits — no pool to replay.

Effective config (quality_floor / max_articles / include_categories) is read from
the local pipeline config rather than hardcoded, so the replay follows config
changes instead of silently using stale constants. Verify it matches production
when the two may have drifted.

Read-only. Never writes to the database. Requires `gh` on PATH.

Usage:
    .venv/bin/python scripts/replay_digest_pool.py <RUN_ID>
    .venv/bin/python scripts/replay_digest_pool.py <RUN_ID> --category 道安政策
"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
from collections import Counter

from dotenv import load_dotenv

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_REPO_ROOT, ".env"))
sys.path.insert(0, _REPO_ROOT)

DEFAULT_REPO = "lukeking/garyu-news-scraper"
BATCH = 10               # long Google News links make bigger `in.(...)` filters unwieldy
# The links live URL-encoded inside the PostgREST call the run made; nothing else
# in the log carries pool membership.
PATCH_LINKS = re.compile(r"/rest/v1/articles\?link=in\.%28(.*?)%29\s")
START_COUNTS = re.compile(r"（選材 (\d+) 篇／池 (\d+) 篇）")


def digest_window(run_id: str, repo: str, category: str) -> tuple:
    """Return (links, 起點錨的選材數, 池數, 起點錨之前最後一行池組成的主體)；讀不到的項目是 None。"""
    log = subprocess.run(
        ["gh", "run", "view", run_id, "--log", "--repo", repo],
        capture_output=True, text=True,
    ).stdout
    if not log:
        sys.exit(f"讀不到 run {run_id} 的 log（gh 失敗，或 log 已過期被清掉）")
    start = log.find(f"正在彙整：{category} · 彙整（")
    if start < 0:
        sys.exit(f"run {run_id} 的 log 沒有「正在彙整：{category} · 彙整（」起點錨"
                 f"——{category} 這週沒發 digest（或 log 格式變了），沒有被消耗的池可重播")
    end = log.find(f"digest[{category}] consumed=", start)
    if end < 0:
        sys.exit(f"run {run_id} 的 log 在彙整之後沒有「digest[{category}] consumed=」終點錨"
                 f"——{category} 的 digest 失敗、池沒被消耗，沒有池可重播")
    links = []
    for m in PATCH_LINKS.finditer(log, start, end):
        links += [s.strip('"') for s in urllib.parse.unquote(m.group(1)).split('","')]
    if not links:
        sys.exit(f"run {run_id} 的 {category} 彙整窗裡沒有任何 PATCH——池沒有被標記，沒有池可重播")
    counts = START_COUNTS.search(log[start:end].split("\n", 1)[0])
    n_selected, n_pool = (int(counts.group(1)), int(counts.group(2))) if counts else (None, None)
    marker = f"digest[{category}] 池組成："
    head = log.rfind(marker, 0, start)
    logged = log[head + len(marker):].split("\n", 1)[0].strip() if head >= 0 else None
    return sorted({l.strip('"') for l in links}), n_selected, n_pool, logged


def links_from_log(run_id: str, repo: str, category: str) -> list:
    """Return the links marked inside `category`'s digest window of the log, deduplicated."""
    return digest_window(run_id, repo, category)[0]


def rows_for(links: list, categories: list) -> list:
    from src.storage import _get_client

    client = _get_client()
    rows = []
    for i in range(0, len(links), BATCH):
        rows += (
            client.table("articles")
            .select("link,title,source,major_category,initial_quality_score,summary")
            .in_("link", links[i:i + BATCH])
            .execute()
        ).data or []
    return [r for r in rows if r.get("major_category") in categories]


def digest_config(category: str) -> dict:
    from src.pipeline_config import load_pipeline_config

    cfg = (load_pipeline_config().get("category_digest") or {}).get(category)
    if not cfg:
        sys.exit(f"本機設定的 category_digest 沒有 {category}——確認 config/pipeline_config.yml")
    return cfg


def composition_line(rows: list, category: str, siblings: list) -> str:
    per = Counter(r["major_category"] for r in rows)
    composition = " ＋ ".join(f"{c} {per.get(c, 0)}" for c in [category] + siblings)
    return f"重建池組成：{composition} = {len(rows)}"


def published_links(week: str, category: str) -> list:
    """已發布報告引用的連結（`source_article_links` 的項目是 dict 或字串）；沒有那一列或沒有連結就結束。"""
    from src.storage import _get_client

    topic = f"{category} · 彙整"
    rows = (
        _get_client().table("hot_topic_reports").select("source_article_links")
        .eq("week_start_date", week).eq("topic_label", topic).execute()
    ).data or []
    if not rows:
        sys.exit(f"hot_topic_reports 沒有 {week}「{topic}」的已發布報告——沒有「當時選進」可對，不補算")
    links = [x["link"] if isinstance(x, dict) else x for x in rows[0].get("source_article_links") or []]
    if not links:
        sys.exit(f"hot_topic_reports 的 {week}「{topic}」沒有引用任何文章——不把整個池標成沒選進")
    return links


def check_line(label: str, got: int, want: int) -> str:
    return f"{label}：重建 {got}／log 起點錨 {want} → {'相同' if got == want else '不同'}"


def pool_records(rows: list, week: str, run_id: str, selected_links: set) -> list:
    from src.analyzer import _is_title_only_article

    return [
        {
            "week": week, "run": run_id, "title": r.get("title"), "link": r["link"],
            "source": r.get("source"), "major_category": r.get("major_category"),
            "initial_quality_score": r.get("initial_quality_score"),
            "summary_len": len(r.get("summary") or ""),
            "title_only": _is_title_only_article(r),
            "selected": r["link"] in selected_links,
        }
        for r in sorted(rows, key=lambda r: r["link"])
    ]


def report(rows: list, category: str, cfg: dict) -> None:
    from src.topic_scoring import select_digest_pool

    siblings = list(cfg.get("include_categories") or [])
    base = {k: cfg[k] for k in ("quality_floor", "max_articles") if k in cfg}
    merged = {**base, "include_categories": siblings}

    print(composition_line(rows, category, siblings))
    print("↑ 對照 log 的「池組成」行，逐項相同才算重建成功（不同時先確認本機 pipeline 設定與 prod 一致，見本檔 docstring）")

    for tag, conf in [("現行(不匯流)", base), ("匯流", merged)]:
        selected, pool, effective = select_digest_pool(rows, category, conf, set())
        if not pool:
            continue
        sources = Counter(a["source"] for a in pool)
        top, top_n = sources.most_common(1)[0]
        print(
            f"{tag}: pool={len(pool)} effective={effective} selected={len(selected)} "
            f"distinct={len(sources)} 最大={top} {top_n}({top_n / len(pool):.1%}) "
            f"抽掉最大剩={len(pool) - top_n}"
        )
    print(f"↑「抽掉最大剩」≥ trigger_count（{cfg.get('trigger_count', 10)}）＝ SC-001 L1 承重解除")

    current, _, _ = select_digest_pool(rows, category, base, set())
    merged_sel, _, _ = select_digest_pool(rows, category, merged, set())
    current_links = {a["link"] for a in current}
    quality = lambda a: float(a.get("initial_quality_score") or 0)
    new = sorted(
        [a for a in merged_sel if a["link"] not in current_links], key=quality, reverse=True
    )
    print(f"\n--- 匯流新進 {len(new)} 篇（SC-003 逐篇判讀用）---")
    for a in new:
        print(f"  {quality(a):.3f} [{a['major_category']}] {(a['title'] or '')[:60]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_id", help="週報的 GitHub Actions run id")
    parser.add_argument("--category", default="道安政策", help="digest 主類別")
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--list", action="store_true",
                        help="逐篇列出池：每篇一行 JSON 到 stdout，說明與自檢行到 stderr；要搭配 --week")
    parser.add_argument("--week", help="--list 用：週報的週一 YYYY-MM-DD，對 hot_topic_reports 的 week_start_date")
    args = parser.parse_args()
    if args.list != bool(args.week):
        parser.error("--list 與 --week 要一起給（--week 是那一週週報的週一，YYYY-MM-DD）")
    info = sys.stderr if args.list else sys.stdout

    cfg = digest_config(args.category)
    siblings = list(cfg.get("include_categories") or [])
    print(f"套用設定：quality_floor={cfg.get('quality_floor')} "
          f"max_articles={cfg.get('max_articles')} include_categories={siblings}", file=info)

    links, n_selected, n_pool, logged = digest_window(args.run_id, args.repo, args.category)
    print(f"從 log 還原 {len(links)} 條被標記的連結", file=info)
    rows = rows_for(links, [args.category] + siblings)
    print(f"DB 取回 {len(rows)} 篇（已濾掉非本池類別）", file=info)
    if not args.list:
        report(rows, args.category, cfg)
        return

    if not rows:
        sys.exit("DB 取回 0 篇——沒有池可列")
    if n_pool is None:
        sys.exit(f"run {args.run_id} 的 log 起點錨讀不出「選材 N 篇／池 M 篇」——log 格式變了，自檢無從比對")
    published = published_links(args.week, args.category)
    records = pool_records(rows, args.week, args.run_id, set(published))
    n_flagged = sum(r["selected"] for r in records)
    rebuilt = composition_line(rows, args.category, siblings)
    print(rebuilt, file=info)
    if logged is None:
        print(f"池組成：log 沒有「digest[{args.category}] 池組成」行，無從逐類比對", file=info)
    else:
        body = rebuilt.split("：", 1)[1]
        print(f"池組成：重建 {body}／log {logged} → {'相同' if body == logged else '不同'}", file=info)
    print(check_line("池篇數", len(rows), n_pool), file=info)
    print(check_line("選進篇數", n_flagged, n_selected), file=info)
    print(f"報告引用 {len(published)} 篇，池內對得上 {n_flagged} 篇", file=info)
    if not n_flagged:
        sys.exit(f"已發布報告引用的 {len(published)} 篇沒有一篇在重建的池裡——{args.week} 與 run {args.run_id} "
                 "很可能對錯了，不把整個池標成沒選進")
    for record in records:
        print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    main()
