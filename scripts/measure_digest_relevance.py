#!/usr/bin/env python3
"""量測政策彙整的相關性判斷（spec 022）：用正式的判斷入口判已知答案的文章，列出跟答案不一致的。
rulings（T008）判裁定集與 FR-010 三篇樣本；replay（T015）拿基準那幾週的池跑判斷與選材，對基準算選進的離題與誤殺。文章從資料庫唯讀照連結讀，會呼叫 Gemini（開跑前照 research.md R4 核可）。
參數與輸出見 --help；import 這支不載 .env、不 import src.analyzer，main() 才依序載入。"""
import argparse
import json
import logging
import math
import os
import sys

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _REPO_ROOT)

_ENV_FILE = os.path.join(_REPO_ROOT, ".env")
_SPEC_DIR = os.path.join(_REPO_ROOT, "specs", "022-policy-digest-relevance")
RULINGS_FILE = os.path.join(_SPEC_DIR, "relevance-rulings.jsonl")
BASELINE_FILE = os.path.join(_SPEC_DIR, "baseline.jsonl")
REVISIONS_FILE = os.path.join(_SPEC_DIR, "baseline-revisions.jsonl")
TOPIC_LABEL = "道安政策"
JUDGED_BASES = ("標題", "摘要")
SKIPPED_BASES = ("全文",)  # 判斷看不到全文（research.md R6）
RULING_KEYS = ("week", "title", "link", "ruling", "reason", "basis", "decided")
BASELINE_KEYS = ("week", "run", "title", "link", "selected", "verdict")
REVISION_KEYS = ("week", "link", "from", "to")
POOL_COLUMNS = "link,title,source,major_category,initial_quality_score,summary"  # 同 replay_digest_pool.py 的 rows_for
VERDICTS = ("切題", "離題")
BATCH = 10  # 長的 Google News 連結讓 in.(...) 過長，同 replay_digest_pool.py
# spec.md FR-010（15-16、118 行）與 tasks.md T008；07-27 那篇同標題 08-10 另有一個連結，不用那個
SAMPLES = (
    ("https://news.google.com/rss/articles/CBMib0FVX3lxTE5GaXVJMzZrbzRHS3NFQzVHM3Rsb0ljdC1KSHNwc1BDMm9XUEhJTC1EWHNDTkF6bFpjcVBKcllVTGctWWNOZ1A0U0YzdHE0WDRBVkV1d2ozMEJBXzYyN2tSN0NrRDZMWDZRVlVTVThDcw?oc=5",
     "07-27 食安會報", "離題"),
    ("https://n.yam.com/Article/20261026249515", "11-05 嘉義科技執法抓垃圾", "離題"),
    ("https://www.storm.mg/lifestyle/11148634", "08-31 駕艙機車修法稿", "切題"),
)
TITLE_ONLY_MARK = "判斷只看得到標題"

DESCRIPTION = (
    "量測政策彙整的相關性判斷（spec 022）：用正式的判斷入口（src/analyzer.py 的 judge_digest_relevance）"
    "判已知答案的文章，列出跟答案不一致的；replay 另外用正式的選材（src/topic_scoring.py）對基準算離題與誤殺。會呼叫 Gemini：開跑前照 specs/022-policy-digest-relevance/research.md R4 "
    "列範圍與估計、核可才跑。先載 repo 根目錄的 .env（資料庫、GEMINI_API_KEY、GEMINI_MODEL_RELEVANCE／GEMINI_MODEL_NAME），"
    "再 import 判斷。"
)
RULINGS_HELP = """\
讀 specs/022-policy-digest-relevance/relevance-rulings.jsonl 裡 basis 是標題或摘要的列
（全文的不送判：判斷看不到全文），加上 FR-010 的三篇樣本；標題與摘要照連結從資料庫
articles 表唯讀讀出。裁定集照檔案順序分 2 批（前一半進位、其餘），樣本 1 批，
每批呼叫一次判斷：一次指令是一次量測，3 次 Gemini 呼叫（失敗重試另計）。

印出（stdout）：
  每批的模型行（相關性判斷的模型設定：…）與「第 N 批…判斷有執行／判斷沒有執行：原因」；
  沒有執行的批，它的列不算一致也不算不一致。
  跟裁定不一致的列，分標題、摘要：週次｜標題｜裁定 → 判定｜判斷原因，標出摘要超過
  400 字（判斷只看到前 400 字）與判斷只看得到標題的。
  彙總：判了幾列、各依據的一致與不一致、切題判成離題與離題判成切題、沒有執行的批（含樣本那批）、
  摘要超過 400 字與只看得到標題的列數。
  三篇樣本的預期 → 判定、相符幾篇。不印摘要內文。

exit code：輸入不合（basis 不認得、缺欄位、裁定不是切題或離題、資料庫查不到連結、
同一連結幾列的標題或摘要不同）印到 stderr、exit 2，一次都不呼叫判斷；其餘 exit 0，
有批沒有執行或有不一致也是 0。"""


REPLAY_HELP = """\
讀 specs/022-policy-digest-relevance/baseline.jsonl（先套用 baseline-revisions.jsonl 的改判）：
每一週的池就是那一週的列，文章照連結從資料庫 articles 表唯讀讀出。每週照本機 pipeline 設定的
category_digest.道安政策 跑現行選材，再把有效池整池交給判斷一次，排除離題的、切題的取前
max_articles 篇（判斷與選材都是週報用的那一組函式）。一次指令是每週一次量測、每週 1 次
Gemini 呼叫（失敗重試另計）；FR-012 要每週 2 次，就跑兩次。

先檢查輸入，對不上就不呼叫判斷：池的每一篇都要在資料庫、類別都還在池的類別裡，現行選材
選出的要跟基準記的「當時選進」相同（不同表示分數、類別或本機設定跟當時不一樣）。

印出（stdout）：
  基準與套用的設定；每週的池（篇數、只有標題、有效池）。
  每週一段：模型行、判斷有執行／判斷沒有執行：原因。沒有執行的那一週照現行選材、這一次
  不算數，不印篇數（印了誤殺會是 0）；用 --week 重跑那一週。
  有執行的週：選進的離題篇數（旁邊是當時選進的離題）與誤殺（被排除、基準是切題），各分
  只依標題與有摘要；逐篇列出選進的離題與每一篇被排除的：週次｜類型｜標題｜來源｜判斷原因｜
  基準判定（排除才有）｜誤殺｜只依標題｜連結。
  彙總：每週一行；有週沒有執行時多一行重跑的參數。不印摘要內文。

exit code：輸入不合印到 stderr、exit 2，一次都不呼叫判斷；其餘 exit 0，有週沒有執行也是 0。"""


class InputError(Exception):
    """輸入跟預期的形狀不合：印到 stderr、exit 2，不呼叫判斷。"""


def load_env_and_analyzer():
    """先載 _ENV_FILE 再 import src.analyzer：它在 import 時就從 GEMINI_MODEL_NAME 定預設模型。"""
    from dotenv import load_dotenv

    load_dotenv(_ENV_FILE)
    from src import analyzer

    return analyzer


def json_lines(path: str):
    """逐行讀 JSONL，給 (行號, 物件)；空白行跳過，不是 JSON 物件的行給 None。"""
    with open(path, encoding="utf-8") as f:
        for no, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                row = None
            yield no, row if isinstance(row, dict) else None


def load_rulings(path: str) -> tuple:
    """回 (送判的列, 不送判的列)，照檔案順序；有一行不合就整份丟 InputError，列出每一行的問題。"""
    kept, skipped, problems = [], [], []
    for no, row in json_lines(path):
        if row is None:
            problems.append(f"第 {no} 行不是 JSON 物件")
        elif missing := [k for k in RULING_KEYS if k not in row]:
            problems.append(f"第 {no} 行缺欄位：{'、'.join(missing)}")
        elif row["basis"] not in JUDGED_BASES + SKIPPED_BASES:
            problems.append(f"第 {no} 行的 basis 是 {row['basis']!r}，不是 標題／摘要／全文")
        elif row["ruling"] not in VERDICTS:
            problems.append(f"第 {no} 行的 ruling 是 {row['ruling']!r}，不是 切題／離題")
        else:
            (kept if row["basis"] in JUDGED_BASES else skipped).append(row)
    if problems:
        raise InputError(f"{os.path.basename(path)} 的輸入變了，不送判：\n" + "\n".join(problems))
    return kept, skipped


def fetch_rows(links: list, columns: str = "link,title,summary") -> dict:
    """照連結唯讀讀 articles 的 columns 那幾欄，每批 BATCH 個；回 {連結: [列…]}，查不到的連結不在裡面。"""
    from src.storage import _get_client

    client = _get_client()
    unique = list(dict.fromkeys(links))
    found = {}
    for i in range(0, len(unique), BATCH):
        rows = client.table("articles").select(columns).in_("link", unique[i:i + BATCH]).execute().data
        for row in rows or []:
            found.setdefault(row["link"], []).append(row)
    return found


def articles_for(links: list) -> dict:
    """每個連結一篇 {"link", "title", "summary"}；查不到、或同一連結幾列的標題或摘要不同就丟 InputError。"""
    found = fetch_rows(links)
    missing = [link for link in dict.fromkeys(links) if link not in found]
    problems = [f"資料庫找不到 {len(missing)} 個連結："] + [f"  {link}" for link in missing] if missing else []
    articles = {}
    for link, rows in found.items():
        versions = sorted({(r.get("title"), r.get("summary")) for r in rows}, key=str)
        if len(versions) > 1:
            problems.append(f"同一個連結在資料庫有 {len(rows)} 列、標題或摘要不同：{link}")
            problems += [f"  標題：{title}｜摘要 {len(summary or '')} 字" for title, summary in versions]
        else:
            articles[link] = {"link": link, "title": versions[0][0], "summary": versions[0][1]}
    if problems:
        raise InputError("\n".join(problems))
    return articles


def split_rulings(rows: list) -> list:
    """裁定集照檔案順序分 2 批：前 ceil(n/2) 列、其餘（research.md R4）；空的批不送。"""
    half = math.ceil(len(rows) / 2)
    return [batch for batch in (rows[:half], rows[half:]) if batch]


def judge(analyzer, no: int, what: str, articles: list) -> tuple:
    """呼叫一次正式的判斷，照它回的 (判定或 None, 原因) 原樣交回，並印這一批有沒有執行。"""
    result, reason = analyzer.judge_digest_relevance(articles, TOPIC_LABEL)
    print(f"第 {no} 批（{what}）判斷有執行" if result is not None else f"第 {no} 批（{what}）判斷沒有執行：{reason}")
    return result, reason


def marks(analyzer, article: dict) -> list:
    limit = analyzer.RELEVANCE_SUMMARY_CHARS
    out = [f"摘要超過 {limit} 字，判斷只看到前 {limit} 字"] if len(article.get("summary") or "") > limit else []
    return out + ([TITLE_ONLY_MARK] if analyzer._is_title_only_article(article) else [])


def print_rulings(analyzer, kept: list, judged: list, articles: dict, failed: int, batches: int) -> None:
    """judged 是 (裁定列, 判定) 的清單，只含有執行的批；failed、batches 連樣本那批一起算。"""
    for basis in JUDGED_BASES:
        rows = [(r, j) for r, j in judged if r["basis"] == basis and j["verdict"] != r["ruling"]]
        print(f"=== 跟裁定不一致：{basis}（{len(rows)} 列）===")
        for r, j in rows:
            print("｜".join([r["week"], r["title"], f"{r['ruling']} → {j['verdict']}", f"判斷原因：{j['reason']}",
                            *marks(analyzer, articles[r["link"]])]))
    print("=== 裁定集彙總 ===")
    print(f"判了 {len(judged)}/{len(kept)} 列")
    print(f"判斷沒有執行的批（含樣本那批）{failed}/{batches}")
    for basis in JUDGED_BASES:
        same = sum(r["basis"] == basis and j["verdict"] == r["ruling"] for r, j in judged)
        differ = sum(r["basis"] == basis and j["verdict"] != r["ruling"] for r, j in judged)
        print(f"{basis}：一致 {same}、不一致 {differ}")
    for ruled, verdict in (("切題", "離題"), ("離題", "切題")):
        print(f"{ruled}判成{verdict} {sum(r['ruling'] == ruled and j['verdict'] == verdict for r, j in judged)} 列")
    limit = analyzer.RELEVANCE_SUMMARY_CHARS
    over = sum(len(articles[r["link"]].get("summary") or "") > limit for r in kept)
    title_only = sum(analyzer._is_title_only_article(articles[r["link"]]) for r in kept)
    print(f"摘要超過 {limit} 字 {over}/{len(kept)} 列")
    print(f"判斷只看得到標題 {title_only}/{len(kept)} 列")


def print_samples(analyzer, result: list | None, reason: str, articles: dict) -> None:
    print("=== 樣本（FR-010）===")
    if result is None:
        print(f"樣本判斷沒有執行：{reason}")
        return
    matched = 0
    for (link, label, expected), j in zip(SAMPLES, result):
        matched += j["verdict"] == expected
        print("｜".join([label, articles[link]["title"], f"預期 {expected} → 判 {j['verdict']}",
                        "相符" if j["verdict"] == expected else "不符", f"判斷原因：{j['reason']}",
                        *marks(analyzer, articles[link])]))
    print(f"樣本相符 {matched}/{len(SAMPLES)}")


def run_rulings(analyzer) -> int:
    try:
        kept, skipped = load_rulings(RULINGS_FILE)
        articles = articles_for([r["link"] for r in kept] + [link for link, _, _ in SAMPLES])
    except InputError as e:
        print(f"[量測] {e}", file=sys.stderr)
        return 2
    per_basis = [f"{basis} {sum(r['basis'] == basis for r in kept)}" for basis in JUDGED_BASES]
    print(f"裁定集送判 {len(kept)} 列（{'、'.join(per_basis)}），全文 {len(skipped)} 列不送判（判斷看不到全文）")
    print(f"樣本 {len(SAMPLES)} 篇（FR-010）")

    batches = split_rulings(kept)
    judged, failed = [], 0
    for no, rows in enumerate(batches, 1):
        result, _ = judge(analyzer, no, f"裁定集 {len(rows)} 列", [articles[r["link"]] for r in rows])
        if result is None:
            failed += 1
        else:
            judged += list(zip(rows, result))
    sample_result, sample_reason = judge(analyzer, len(batches) + 1, f"樣本 {len(SAMPLES)} 篇",
                                         [articles[link] for link, _, _ in SAMPLES])

    print_rulings(analyzer, kept, judged, articles, failed + (sample_result is None), len(batches) + 1)
    print_samples(analyzer, sample_result, sample_reason, articles)
    return 0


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
    found = fetch_rows(links, POOL_COLUMNS)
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


def _by_title_only(articles: list, title_only: set) -> str:
    n = sum(a["link"] in title_only for a in articles)
    return f"只依標題 {n}、有摘要 {len(articles) - n}"


def replay_week(analyzer, plan: dict, max_articles: int) -> tuple:
    """一週判一次、照判定選材、對基準印這一週的段落；回 (判斷有沒有執行, 彙總行的內容)。
    退回的條件跟週報的 _select_by_relevance 相同：判斷丟例外、回 None，或判定對不上有效池。"""
    from src.topic_scoring import select_on_topic

    week, base, effective = plan["week"], plan["base"], plan["effective"]
    print(f"=== {week}（run {plan['run']}）===")
    try:
        verdicts, reason = analyzer.judge_digest_relevance(effective, TOPIC_LABEL)
    except Exception as e:
        verdicts, reason = None, f"呼叫失敗：{type(e).__name__}"
    if verdicts is not None:
        try:
            chosen, excluded = select_on_topic(effective, verdicts, max_articles)
        except Exception as e:
            verdicts, reason = None, f"{type(e).__name__}: {e}"
    if verdicts is None:
        print(f"判斷沒有執行：{reason}（照現行選材，這一次不算數）")
        return False, f"判斷沒有執行，不算數：{reason}"
    print("判斷有執行")
    title_only = {v["link"] for v in verdicts if v["title_only"]}
    reasons = {v["link"]: v["reason"] for v in verdicts}
    off = [a for a in chosen if base[a["link"]]["verdict"] == "離題"]
    kills = [x["article"] for x in excluded if base[x["article"]["link"]]["verdict"] == "切題"]
    then = sum(r["selected"] and r["verdict"] == "離題" for r in base.values())
    off_split, kill_split = _by_title_only(off, title_only), _by_title_only(kills, title_only)
    print(f"選進 {len(chosen)} 篇：離題 {len(off)}（{off_split}；當時選進的離題 {then}）")
    print(f"排除 {len(excluded)}/{len(effective)}：誤殺 {len(kills)}（{kill_split}）、基準也是離題 {len(excluded) - len(kills)}")
    for a in off:
        print("｜".join([week, "選進的離題", a.get("title") or "", a.get("source") or "", f"判斷原因：{reasons[a['link']]}",
                        *(["只依標題"] if a["link"] in title_only else []), a["link"]]))
    for a in (x["article"] for x in excluded):
        verdict = base[a["link"]]["verdict"]
        print("｜".join([week, "排除", a.get("title") or "", a.get("source") or "", f"判斷原因：{reasons[a['link']]}",
                        f"基準{verdict}", *(["誤殺"] if verdict == "切題" else []),
                        *(["只依標題"] if a["link"] in title_only else []), a["link"]]))
    return True, (f"選進的離題 {len(off)}（{off_split}；當時 {then}）｜誤殺 {len(kills)}（{kill_split}）"
                  f"｜排除 {len(excluded)}/{len(effective)}")


def run_replay(analyzer, weeks: list, check_only: bool) -> int:
    try:
        baseline, applied = load_baseline(BASELINE_FILE, REVISIONS_FILE)
        cfg = digest_config()
        plans = replay_plans(baseline, cfg, weeks)
    except InputError as e:
        print(f"[量測] {e}", file=sys.stderr)
        return 2
    print(f"基準 {len(baseline)} 列、{len({r['week'] for r in baseline})} 週，套用改判 {applied} 列")
    print(f"套用設定：quality_floor={cfg.get('quality_floor')} max_articles={cfg.get('max_articles')} "
          f"include_categories={list(cfg.get('include_categories') or [])}")
    for p in plans:
        title_only = sum(analyzer._is_title_only_article(a) for a in p["pool"])
        print(f"{p['week']}（run {p['run']}）：池 {len(p['pool'])} 篇（只有標題 {title_only}）、有效池 {len(p['effective'])} 篇；"
              f"現行選材 {len(p['selected'])} 篇跟當時選進的相同")
    if check_only:
        print("--check：只檢查輸入，不呼叫判斷")
        return 0
    print(f"重播 {len(plans)} 週，每週呼叫 1 次判斷")
    results = [(p["week"], *replay_week(analyzer, p, int(cfg.get("max_articles", 15)))) for p in plans]
    print("=== 重播彙總 ===")
    print(f"判斷有執行 {sum(ran for _, ran, _ in results)}/{len(results)} 週")
    for week, _, text in results:
        print(f"{week}｜{text}")
    if failed := [week for week, ran, _ in results if not ran]:
        print("沒有執行的週要重跑：replay " + " ".join(f"--week {week}" for week in failed))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    modes = parser.add_subparsers(dest="mode", required=True, metavar="模式")
    modes.add_parser("rulings", help="判裁定集與 FR-010 三篇樣本（T008）", description=RULINGS_HELP,
                     formatter_class=argparse.RawDescriptionHelpFormatter)
    replay = modes.add_parser("replay", help="基準那幾週的池跑新選材，對基準算選進的離題與誤殺（T015）",
                              description=REPLAY_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    replay.add_argument("--week", action="append", default=[], metavar="YYYY-MM-DD",
                        help="只重播這一週，可以給幾次；沒給就是基準裡的每一週")
    replay.add_argument("--check", action="store_true", help="只檢查輸入、印每週的池，不呼叫判斷")
    args = parser.parse_args(argv)

    analyzer = load_env_and_analyzer()
    # 只接 analyzer 的 logger：模型行與 Gemini 的重試、失敗照順序印進 stdout；httpx 的請求行帶資料庫網址，不接
    log = logging.getLogger(analyzer.__name__)
    handler, level = logging.StreamHandler(sys.stdout), log.level
    handler.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    try:
        return run_rulings(analyzer) if args.mode == "rulings" else run_replay(analyzer, args.week, args.check)
    finally:
        log.removeHandler(handler)
        log.setLevel(level)


if __name__ == "__main__":
    sys.exit(main())
