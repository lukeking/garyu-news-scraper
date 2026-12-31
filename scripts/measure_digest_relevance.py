#!/usr/bin/env python3
"""量測政策彙整的收錄判斷（spec 022），判斷與選材都跑正式的入口；文章從資料庫唯讀照連結讀，會呼叫 Gemini、會抓文章的網頁（開跑前照 research.md R4 核可）。
samples 判 FR-010 三篇、replay 重播基準那幾週對離題篇數、pool 判一份池（檔由 scripts/replay_digest_pool.py <RUN_ID> --list --week <週> 產生）；samples、pool 各最多 4 次呼叫，replay 每週最多 4 次。
參數與輸出見 --help；import 這支不載 .env、不 import src.analyzer，main() 才依序載入。"""
import argparse
import json
import logging
import os
import sys
from collections import Counter

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _REPO_ROOT)

_ENV_FILE = os.path.join(_REPO_ROOT, ".env")
_SPEC_DIR = os.path.join(_REPO_ROOT, "specs", "022-policy-digest-relevance")
BASELINE_FILE = os.path.join(_SPEC_DIR, "baseline.jsonl")
REVISIONS_FILE = os.path.join(_SPEC_DIR, "baseline-revisions.jsonl")
TOPIC_LABEL = "道安政策"
BASELINE_KEYS = ("week", "run", "title", "link", "selected", "verdict")
REVISION_KEYS = ("week", "link", "from", "to")
POOL_KEYS = ("week", "link")
POOL_COLUMNS = "link,title,source,major_category,initial_quality_score,summary"  # 同 replay_digest_pool.py 的 rows_for
VERDICTS = ("切題", "離題")
LISTED_ORDER = ("收", "有疑慮", "不收")  # 逐篇列出的先後
BASES = ("標題", "內文", "簡介", "只有標題")
LOGGERS = ("src.analyzer", "src.gn_resolver")
BATCH = 10  # 長的 Google News 連結讓 in.(...) 過長，同 replay_digest_pool.py
# spec.md FR-010 與 tasks.md T008，第三個值是不是離題樣本；07-27 那篇同標題 08-10 另有一個連結，不用那個
SAMPLES = (
    ("https://news.google.com/rss/articles/CBMib0FVX3lxTE5GaXVJMzZrbzRHS3NFQzVHM3Rsb0ljdC1KSHNwc1BDMm9XUEhJTC1EWHNDTkF6bFpjcVBKcllVTGctWWNOZ1A0U0YzdHE0WDRBVkV1d2ozMEJBXzYyN2tSN0NrRDZMWDZRVlVTVThDcw?oc=5",
     "07-27 食安會報", True),
    ("https://n.yam.com/Article/20261026249515", "11-05 嘉義科技執法抓垃圾", True),
    ("https://www.storm.mg/lifestyle/11148634", "08-31 駕艙機車修法稿", False),
)

DESCRIPTION = (
    "量測政策彙整的收錄判斷（spec 022）：用正式的判斷（src/analyzer.py 的 judge_digest_inclusion）與選材"
    "（src/topic_scoring.py 的 select_included）判 FR-010 的三篇樣本、基準那幾週的池，或一份池。會呼叫 Gemini、會抓文章的網頁："
    "開跑前照 specs/022-policy-digest-relevance/research.md R4 列範圍與估計、核可才跑。一次指令是一次量測。先載 repo 根目錄的 .env"
    "（資料庫、GEMINI_API_KEY、GEMINI_MODEL_RELEVANCE／GEMINI_MODEL_NAME、GEMINI_RELEVANCE_MAX_OUTPUT_TOKENS），再 import 判斷。"
)
COMMON_HELP = """\
一次判斷分兩步，各 1 次呼叫，回應不合契約時各重送 1 次；第一步有疑慮的才去抓文章的網頁。

最後一行印這次指令送出幾次生成式 AI 呼叫：HTTP 重試也算，所以可能比上面的最多次數多。不印摘要與內文。

exit code：輸入不合印到 stderr、exit 2，一次都不呼叫判斷；其餘 exit 0，判斷沒有執行也是 0。"""
SAMPLES_HELP = """\
判 FR-010 的三篇樣本（07-27、11-05 兩篇離題，08-31 駕艙機車修法稿），三篇一起判一次，
最多 4 次 Gemini 呼叫。文章照連結從資料庫 articles 表唯讀讀出。

印出（stdout）：判斷的 log、每篇的判定、依據與判斷原因。離題的兩篇判不收才算相符（有疑慮不算）；
第三篇要人看原因：值不值得收沒有預先定答案，但不能以離題為由判不收（SC-004）。

""" + COMMON_HELP
REPLAY_HELP = """\
讀 specs/022-policy-digest-relevance/baseline.jsonl（先套用 baseline-revisions.jsonl 的改判）：
每一週的池就是那一週的列，文章照連結從資料庫 articles 表唯讀讀出。每週照本機 pipeline 設定的
category_digest.道安政策 跑現行選材，再把有效池整池判一次，判收的取前 max_articles 篇。
每週最多 4 次 Gemini 呼叫；FR-012 要每週至少 2 次量測，就跑兩次。

先檢查輸入，對不上就不呼叫判斷：池的每一篇都要在資料庫、類別都還在池的類別裡，現行選材
選出的要跟基準記的「當時選進」相同（不同表示分數、類別或本機設定跟當時不一樣）。

印出（stdout）：
  基準與套用的設定；每週的池（篇數、只有標題、有效池）。
  每週一段：判斷的 log、判斷有執行／判斷沒有執行：原因。沒有執行的那一週照現行選材、這一次
  不算數，不印篇數；用 --week 重跑那一週。
  有執行的週：選進與判收幾篇、選進的離題幾篇（跟當時選進的離題比，多了就是變多，SC-002）、
  不收與有疑慮幾篇、整個有效池照各種依據判的篇數；再逐篇列出，收、有疑慮、不收各照分數由高到低：
  週次｜判定｜標題｜來源｜判斷原因｜依據｜基準判定｜選進｜選進的離題｜連結。
  彙總：每週一行；有週沒有執行時多一行重跑的參數。

""" + COMMON_HELP
POOL_HELP = """\
判一份池一次（SC-003 的盲測），最多 4 次 Gemini 呼叫。池檔由下面這條產生：

  .venv/bin/python scripts/replay_digest_pool.py <RUN_ID> --list --week <週一 YYYY-MM-DD> > <檔>

每行一個 JSON 物件，只用 week 與 link，整份要是同一週、連結不重複；文章照連結從資料庫 articles 表
唯讀讀出，低於本機 pipeline 設定 category_digest.道安政策 的 quality_floor 的不送判。不讀基準檔。

印出（stdout）：池與有效池幾篇、判斷的 log、判斷有執行／判斷沒有執行：原因；有執行時印選進與判收、
不收與有疑慮、各種依據的篇數，再逐篇列出，收、有疑慮、不收各照分數由高到低：
週次｜判定｜標題｜來源｜判斷原因｜依據｜選進｜連結。

""" + COMMON_HELP


class InputError(Exception):
    """輸入跟預期的形狀不合：印到 stderr、exit 2，不呼叫判斷。"""


def load_env_and_analyzer():
    """先載 _ENV_FILE 再 import src.analyzer：它在 import 時就從 GEMINI_MODEL_NAME 定預設模型。"""
    from dotenv import load_dotenv

    load_dotenv(_ENV_FILE)
    from src import analyzer

    return analyzer


def json_lines(path: str):
    """逐行讀 JSONL，給 (行號, 物件)；空白行跳過，不是 JSON 物件的行（編碼壞掉的也算）給 None。"""
    with open(path, "rb") as f:
        for no, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except (ValueError, RecursionError):
                row = None
            yield no, row if isinstance(row, dict) else None


def fetch_rows(links: list) -> dict:
    """照連結唯讀讀 articles 的 POOL_COLUMNS 那幾欄，每批 BATCH 個；回 {連結: [列…]}，查不到的連結不在裡面。"""
    from src.storage import _get_client

    client = _get_client()
    unique = list(dict.fromkeys(links))
    found = {}
    for i in range(0, len(unique), BATCH):
        rows = client.table("articles").select(POOL_COLUMNS).in_("link", unique[i:i + BATCH]).execute().data
        for row in rows or []:
            found.setdefault(row["link"], []).append(row)
    return found


def load_baseline(path: str, revisions_path: str) -> tuple:
    """回 (基準列, 套用了幾列改判)，照檔案順序；verdict 是套用 revisions 之後的（FR-011：原列不覆寫，讀的先套用）。
    有一行不合就丟 InputError，列出每一行的問題。"""
    rows, by_key, problems = [], {}, []
    name = os.path.basename(path)
    for no, row in json_lines(path):
        if row is None:
            problems.append(f"{name} 第 {no} 行不是 JSON 物件")
        elif missing := [k for k in BASELINE_KEYS if k not in row]:
            problems.append(f"{name} 第 {no} 行缺欄位：{'、'.join(missing)}")
        elif row["verdict"] not in VERDICTS:
            problems.append(f"{name} 第 {no} 行的 verdict 是 {row['verdict']!r}，不是 切題／離題")
        elif not isinstance(row["selected"], bool):
            problems.append(f"{name} 第 {no} 行的 selected 是 {row['selected']!r}，不是 true／false")
        elif (row["week"], row["link"]) in by_key:
            problems.append(f"{name} 第 {no} 行跟前面的列重複：{row['week']} {row['link']}")
        else:
            by_key[row["week"], row["link"]] = row
            rows.append(row)
    name, applied = os.path.basename(revisions_path), 0
    for no, rev in json_lines(revisions_path):
        if rev is None:
            problems.append(f"{name} 第 {no} 行不是 JSON 物件")
        elif missing := [k for k in REVISION_KEYS if k not in rev]:
            problems.append(f"{name} 第 {no} 行缺欄位：{'、'.join(missing)}")
        elif (target := by_key.get((rev["week"], rev["link"]))) is None:
            problems.append(f"{name} 第 {no} 行改判的文章不在基準裡：{rev['week']} {rev['link']}")
        elif rev["from"] != target["verdict"]:
            problems.append(f"{name} 第 {no} 行的 from 是 {rev['from']!r}，基準那一列現在是 {target['verdict']!r}")
        elif rev["to"] not in VERDICTS:
            problems.append(f"{name} 第 {no} 行的 to 是 {rev['to']!r}，不是 切題／離題")
        else:
            target["verdict"] = rev["to"]
            applied += 1
    if problems:
        raise InputError("基準的輸入變了，不重播：\n" + "\n".join(problems))
    return rows, applied


def pool_articles(links: list) -> dict:
    """每個連結一篇（POOL_COLUMNS 的欄位；articles.link 是 UNIQUE）；有查不到的就丟 InputError。"""
    found = fetch_rows(links)
    if missing := [link for link in dict.fromkeys(links) if link not in found]:
        raise InputError("\n".join([f"資料庫找不到 {len(missing)} 個連結："] + [f"  {link}" for link in missing]))
    return {link: rows[0] for link, rows in found.items()}


def digest_config() -> dict:
    """本機 pipeline 設定裡這個彙整類別的那一段（週報讀的同一份）；沒有就丟 InputError。"""
    from src.pipeline_config import load_pipeline_config

    cfg = (load_pipeline_config().get("category_digest") or {}).get(TOPIC_LABEL)
    if not cfg:
        raise InputError(f"本機設定的 category_digest 沒有 {TOPIC_LABEL}：確認 config/pipeline_config.yml")
    return cfg


def replay_plans(baseline: list, cfg: dict, weeks: list) -> list:
    """每週一份重播輸入（基準列、池、有效池、現行選材），週次由早到晚；weeks 空的就是基準裡的每一週。
    有一週對不上基準（不在池裡、現行選材跟當時選進的不同）就丟 InputError，列出每一週的問題。"""
    from src.topic_scoring import digest_effective_pool, select_digest_pool

    known = sorted({r["week"] for r in baseline})
    if unknown := [w for w in weeks if w not in known]:
        raise InputError(f"基準沒有這幾週：{'、'.join(unknown)}（有的是 {'、'.join(known)}）")
    wanted = [w for w in known if not weeks or w in weeks]
    articles = pool_articles([r["link"] for r in baseline if r["week"] in wanted])
    plans, problems = [], []
    for week in wanted:
        base = {r["link"]: r for r in baseline if r["week"] == week}
        selected, pool, _ = select_digest_pool([articles[link] for link in base], TOPIC_LABEL, cfg, set())
        outside = sorted(set(base) - {a["link"] for a in pool})
        then, now = {link for link, r in base.items() if r["selected"]}, {a["link"] for a in selected}
        if outside:
            problems.append(f"{week}：{len(outside)} 篇不在重建的池裡（資料庫的類別不在 {TOPIC_LABEL} 與匯流的類別裡）：")
            problems += [f"  {link}" for link in outside]
        elif now != then:
            problems.append(f"{week}：現行選材跟當時選進的不同（多 {len(now - then)}、少 {len(then - now)}）："
                            "資料庫的分數或本機設定跟當時不一樣")
        plans.append({"week": week, "run": next(iter(base.values()))["run"], "base": base, "pool": pool,
                      "effective": digest_effective_pool(pool, cfg), "selected": selected})
    if problems:
        raise InputError("重播的輸入對不上基準，不呼叫判斷：\n" + "\n".join(problems))
    return plans


def judge_pool(analyzer, articles: list, max_articles: int) -> tuple:
    """判一次、照判定選材：回 ({"verdicts", "chosen", "included"}, "")；沒有執行回 (None, 原因)。
    退回的條件跟週報的 _select_by_inclusion 相同：判斷丟例外、回 None，或判定對不上有效池；另外空的有效池也算沒有執行。"""
    from src.topic_scoring import select_included

    if not articles:
        return None, "有效池是空的，沒有文章可判"
    try:
        verdicts, reason = analyzer.judge_digest_inclusion(articles, TOPIC_LABEL)
    except Exception as e:
        return None, f"呼叫失敗：{type(e).__name__}"
    if verdicts is None:
        return None, reason
    try:
        chosen, _, included = select_included(articles, verdicts, max_articles)
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"
    return {"verdicts": verdicts, "chosen": chosen, "included": included}, ""


def excluded_text(result: dict) -> str:
    n = Counter(v["verdict"] for v in result["verdicts"])
    return f"不收 {n['不收']}、有疑慮 {n['有疑慮']}"


def bases_text(result: dict) -> str:
    n = Counter(v["basis"] for v in result["verdicts"])
    return "依據：" + "、".join(f"{basis} {n[basis]}" for basis in BASES)


def print_articles(week: str, articles: list, result: dict, base: dict) -> None:
    """有效池每篇一行，收、有疑慮、不收各照有效池的順序；base 是這一週的基準（連結 → 列），沒有基準給 {}。"""
    chosen = {a["link"] for a in result["chosen"]}
    for verdict in LISTED_ORDER:
        for a, v in zip(articles, result["verdicts"]):
            if v["verdict"] != verdict:
                continue
            selected, topic = a["link"] in chosen, base[a["link"]]["verdict"] if base else None
            print("｜".join([week, verdict, a.get("title") or "", a.get("source") or "", f"判斷原因：{v['reason']}",
                            f"依據：{v['basis']}", *([f"基準{topic}"] if base else []), *(["選進"] if selected else []),
                            *(["選進的離題"] if selected and topic == "離題" else []), a["link"]]))


def run_samples(analyzer) -> bool:
    found = pool_articles([link for link, _, _ in SAMPLES])
    articles = [found[link] for link, _, _ in SAMPLES]
    print("=== 樣本（FR-010）===")
    result, reason = judge_pool(analyzer, articles, len(articles))
    if result is None:
        print(f"樣本判斷沒有執行：{reason}")
        return True
    matched = 0
    for (_, label, off_topic), a, v in zip(SAMPLES, articles, result["verdicts"]):
        same = v["verdict"] == "不收"
        matched += off_topic and same
        note = ("相符" if same else "不符") if off_topic else "原因要人看：不能以離題為由判不收"
        print("｜".join([label, a.get("title") or "", f"判定 {v['verdict']}", f"依據：{v['basis']}",
                        f"判斷原因：{v['reason']}", note]))
    print(f"離題樣本相符 {matched}/{sum(off_topic for _, _, off_topic in SAMPLES)}")
    return True


def replay_week(analyzer, plan: dict, max_articles: int) -> tuple:
    """一週判一次、照判定選材、對基準印這一週的段落；回 (判斷有沒有執行, 彙總行的內容)。"""
    week, base, effective = plan["week"], plan["base"], plan["effective"]
    print(f"=== {week}（run {plan['run']}）===")
    result, reason = judge_pool(analyzer, effective, max_articles)
    if result is None:
        print(f"判斷沒有執行：{reason}（照現行選材，這一次不算數）")
        return False, f"判斷沒有執行，不算數：{reason}"
    print("判斷有執行")
    chosen, included, excluded = len(result["chosen"]), result["included"], excluded_text(result)
    off = sum(base[a["link"]]["verdict"] == "離題" for a in result["chosen"])
    then = sum(r["selected"] and r["verdict"] == "離題" for r in base.values())
    print(f"選進 {chosen} 篇（判收 {included} 篇）：離題 {off}（當時選進的離題 {then}），{'變多' if off > then else '沒有變多'}")
    print(f"{excluded}；{bases_text(result)}")
    print_articles(week, effective, result, base)
    return True, f"選進 {chosen}（判收 {included}）｜選進的離題 {off}（當時 {then}）｜{excluded}"


def run_replay(analyzer, weeks: list, check_only: bool) -> bool:
    baseline, applied = load_baseline(BASELINE_FILE, REVISIONS_FILE)
    cfg = digest_config()
    plans = replay_plans(baseline, cfg, weeks)
    print(f"基準 {len(baseline)} 列、{len({r['week'] for r in baseline})} 週，套用改判 {applied} 列")
    print(f"套用設定：quality_floor={cfg.get('quality_floor')} max_articles={cfg.get('max_articles')} "
          f"include_categories={list(cfg.get('include_categories') or [])}")
    for p in plans:
        title_only = sum(analyzer._is_title_only_article(a) for a in p["pool"])
        print(f"{p['week']}（run {p['run']}）：池 {len(p['pool'])} 篇（只有標題 {title_only}）、有效池 {len(p['effective'])} 篇；"
              f"現行選材 {len(p['selected'])} 篇跟當時選進的相同")
    if check_only:
        print("--check：只檢查輸入，不呼叫判斷")
        return False
    print(f"重播 {len(plans)} 週，每週判一次（每次最多 4 次生成式 AI 呼叫）")
    results = [(p["week"], *replay_week(analyzer, p, int(cfg.get("max_articles", 15)))) for p in plans]
    print("=== 重播彙總 ===")
    print(f"判斷有執行 {sum(ran for _, ran, _ in results)}/{len(results)} 週")
    for week, _, text in results:
        print(f"{week}｜{text}")
    if failed := [week for week, ran, _ in results if not ran]:
        print("沒有執行的週要重跑：replay " + " ".join(f"--week {week}" for week in failed))
    return True


def load_pool(path: str) -> tuple:
    """回 (週, 連結清單)，照檔案順序；讀不到檔、有一行不合、不只一週或是空的，就丟 InputError。"""
    name, weeks, links, problems = os.path.basename(path), set(), [], []
    try:
        for no, row in json_lines(path):
            if row is None:
                problems.append(f"{name} 第 {no} 行不是 JSON 物件")
            elif missing := [k for k in POOL_KEYS if not isinstance(row.get(k), str)]:
                problems.append(f"{name} 第 {no} 行缺欄位或不是文字：{'、'.join(missing)}")
            elif row["link"] in links:
                problems.append(f"{name} 第 {no} 行跟前面的列重複：{row['link']}")
            else:
                weeks.add(row["week"])
                links.append(row["link"])
    except OSError as e:
        raise InputError(f"讀不到池檔 {path}：{e.strerror}") from e
    if len(weeks) > 1:
        problems.append(f"{name} 有不只一週：{'、'.join(sorted(weeks))}")
    if not links and not problems:
        problems.append(f"{name} 是空的，沒有文章可判")
    if problems:
        raise InputError("池檔的內容不合，不呼叫判斷：\n" + "\n".join(problems))
    return weeks.pop(), links


def run_pool(analyzer, path: str) -> bool:
    from src.topic_scoring import digest_effective_pool

    week, links = load_pool(path)
    cfg = digest_config()
    found = pool_articles(links)
    effective = digest_effective_pool([found[link] for link in links], cfg)
    print(f"=== {week} 的池：{len(links)} 篇，有效池 {len(effective)} 篇 ===")
    result, reason = judge_pool(analyzer, effective, int(cfg.get("max_articles", 15)))
    if result is None:
        print(f"判斷沒有執行：{reason}（照現行選材，這一次不算數）")
        return True
    print("判斷有執行")
    print(f"選進 {len(result['chosen'])} 篇（判收 {result['included']} 篇）")
    print(f"{excluded_text(result)}；{bases_text(result)}")
    print_articles(week, effective, result, {})
    return True


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    modes = parser.add_subparsers(dest="mode", required=True, metavar="模式")
    raw = argparse.RawDescriptionHelpFormatter
    modes.add_parser("samples", help="判 FR-010 的三篇樣本（SC-004），最多 4 次呼叫", description=SAMPLES_HELP, formatter_class=raw)
    replay = modes.add_parser("replay", help="重播基準那幾週的池，對基準算選進的離題（SC-002），每週最多 4 次呼叫",
                              description=REPLAY_HELP, formatter_class=raw)
    replay.add_argument("--week", action="append", default=[], metavar="YYYY-MM-DD",
                        help="只重播這一週，可以給幾次；沒給就是基準裡的每一週")
    replay.add_argument("--check", action="store_true", help="只檢查輸入、印每週的池，不呼叫判斷")
    pool = modes.add_parser("pool", help="判 replay_digest_pool.py --list 產生的一份池（SC-003 的盲測），最多 4 次呼叫",
                            description=POOL_HELP, formatter_class=raw)
    pool.add_argument("file", metavar="檔", help="池檔，每行一個 JSON 物件")
    args = parser.parse_args(argv)

    analyzer = load_env_and_analyzer()
    # 只接這兩支的 logger：模型行、用量、Gemini 的重試、抓內文照順序印進 stdout；httpx 的請求行帶資料庫網址，不接
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logs = [(log, log.level) for log in map(logging.getLogger, LOGGERS)]
    for log, _ in logs:
        log.addHandler(handler)
        log.setLevel(logging.INFO)
    before = analyzer.get_call_counts()["generative"]
    try:
        if args.mode == "samples":
            judged = run_samples(analyzer)
        elif args.mode == "replay":
            judged = run_replay(analyzer, args.week, args.check)
        else:
            judged = run_pool(analyzer, args.file)
    except InputError as e:
        print(f"[量測] {e}", file=sys.stderr)
        return 2
    finally:
        for log, level in logs:
            log.removeHandler(handler)
            log.setLevel(level)
    if judged:
        print(f"生成式 AI 呼叫 {analyzer.get_call_counts()['generative'] - before} 次（HTTP 重試也算）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
