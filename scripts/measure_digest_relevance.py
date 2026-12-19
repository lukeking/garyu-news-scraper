#!/usr/bin/env python3
"""量測政策彙整的相關性判斷（spec 022）：用正式的判斷入口判已知答案的文章，列出跟答案不一致的。
rulings 模式（T008）判裁定集與 FR-010 三篇樣本；文章從資料庫唯讀照連結讀，會呼叫 Gemini（開跑前照 research.md R4 核可）。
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
RULINGS_FILE = os.path.join(_REPO_ROOT, "specs", "022-policy-digest-relevance", "relevance-rulings.jsonl")
TOPIC_LABEL = "道安政策"
JUDGED_BASES = ("標題", "摘要")
SKIPPED_BASES = ("全文",)  # 判斷看不到全文（research.md R6）
RULING_KEYS = ("week", "title", "link", "ruling", "reason", "basis", "decided")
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
    "判已知答案的文章，列出跟答案不一致的。會呼叫 Gemini：開跑前照 specs/022-policy-digest-relevance/research.md R4 "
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


class InputError(Exception):
    """輸入跟預期的形狀不合：印到 stderr、exit 2，不呼叫判斷。"""


def load_env_and_analyzer():
    """先載 _ENV_FILE 再 import src.analyzer：它在 import 時就從 GEMINI_MODEL_NAME 定預設模型。"""
    from dotenv import load_dotenv

    load_dotenv(_ENV_FILE)
    from src import analyzer

    return analyzer


def load_rulings(path: str) -> tuple:
    """回 (送判的列, 不送判的列)，照檔案順序；有一行不合就整份丟 InputError，列出每一行的問題。"""
    kept, skipped, problems = [], [], []
    with open(path, encoding="utf-8") as f:
        for no, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                row = None
            if not isinstance(row, dict):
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


def fetch_rows(links: list) -> dict:
    """照連結唯讀讀 articles 的 link、title、summary，每批 BATCH 個；回 {連結: [列…]}，查不到的連結不在裡面。"""
    from src.storage import _get_client

    client = _get_client()
    unique = list(dict.fromkeys(links))
    found = {}
    for i in range(0, len(unique), BATCH):
        rows = client.table("articles").select("link,title,summary").in_("link", unique[i:i + BATCH]).execute().data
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


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    modes = parser.add_subparsers(dest="mode", required=True, metavar="模式")
    modes.add_parser("rulings", help="判裁定集與 FR-010 三篇樣本（T008）", description=RULINGS_HELP,
                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.parse_args(argv)

    analyzer = load_env_and_analyzer()
    # 只接 analyzer 的 logger：模型行與 Gemini 的重試、失敗照順序印進 stdout；httpx 的請求行帶資料庫網址，不接
    log = logging.getLogger(analyzer.__name__)
    handler, level = logging.StreamHandler(sys.stdout), log.level
    handler.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    try:
        return run_rulings(analyzer)
    finally:
        log.removeHandler(handler)
        log.setLevel(level)


if __name__ == "__main__":
    sys.exit(main())
