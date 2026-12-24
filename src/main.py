"""
main.py
Garyu News Scraper 主程式入口
執行流程：各 Category 模組依序執行 collect → filter → analyze → publish
"""

import logging
import os
import sys

try:
    from dotenv import load_dotenv
    loaded = load_dotenv(override=False)
    if loaded:
        print("[dotenv] 已載入 .env（本機測試模式）", flush=True)
except ImportError:
    pass

from src import run_mode
from src.analyzer import get_call_counts, get_kb_miss_summary
from src.pipeline.traffic import TrafficCategory
from src.pipeline.ffxiv import FFXIVCategory

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)

CATEGORIES = [TrafficCategory(), FFXIVCategory()]
CATEGORY_ENV = "GARYU_CATEGORY"


def main():
    # 模式與類別先驗：不認得的值在收集之前就丟錯；不能放進下面逐類別的 try，那裡會把例外吞掉
    mode = run_mode.current()
    selected, skipped = _select_categories()
    if any(c.name == FFXIVCategory.name for c in selected):
        from src.collector import forum_window_settings
        forum_window_settings()  # 論壇窗口的兩個設定同理先驗，只在跑 FFXIV 時讀（contracts/forum-window.md）
    if run_mode.is_dry_run():
        logger.info(run_mode.start_line())
    start_counts = get_call_counts()
    try:
        _run(mode, selected, skipped)
    finally:
        _log_call_counts(start_counts)


def _select_categories() -> tuple[list, list]:
    """回傳（要跑的, 略過的）類別。沒設或空字串是全部；不認得的值直接丟錯，不退回全部。"""
    raw = os.environ.get(CATEGORY_ENV)
    value = (raw or "").strip()
    if not value:
        return list(CATEGORIES), []
    names = [c.name for c in CATEGORIES]
    if value in names:
        return [c for c in CATEGORIES if c.name == value], [c for c in CATEGORIES if c.name != value]
    raise ValueError(f"{CATEGORY_ENV} 的值不認得：{raw!r}；認得的值：{'、'.join(names)}（沒設或空字串是全部都跑）")


def _log_call_counts(start: dict) -> None:
    """不發布時印結尾那一行（這次 main() 送出的請求數）；正式模式什麼都不印。"""
    now = get_call_counts()
    line = run_mode.end_line(now["generative"] - start["generative"], now["embedding"] - start["embedding"])
    if line:
        logger.info(line)


def _run(mode: str, categories: list, skipped: list) -> None:
    logger.info("========== Garyu News Scraper 開始執行 ==========")
    if skipped:
        logger.info("[類別] 只跑 %s；略過 %s（%s）", "、".join(c.name for c in categories),
                    "、".join(c.name for c in skipped), CATEGORY_ENV)

    all_analyzed = []
    failed = []  # 丟出例外的類別：其他類別照跑完，最後由 _exit_failed 讓這一步以失敗結束
    stopped = False  # 第一級有沒有在某個類別的分析之前停下
    for cat in categories:
        try:
            logger.info("--- [%s] 開始處理 ---", cat.name)
            raw      = cat.collect()
            filtered = cat.filter(raw)
            if not filtered:
                logger.info("[%s] 過濾後無文章，跳過", cat.name)
                continue
            if mode == run_mode.DRY_INPUT and cat.llm_stage:
                logger.info(run_mode.stop_line(cat.llm_stage))
                stopped = True
                continue
            analyzed = cat.analyze(filtered)
            cat.publish(analyzed)
            all_analyzed.extend(analyzed)
            logger.info("--- [%s] 完成：%d 篇 ---", cat.name, len(analyzed))
        except Exception as e:
            logger.error("[%s] 處理失敗：%s", cat.name, e)
            failed.append(cat.name)

    if not all_analyzed:
        if failed:
            _exit_failed(failed)
        if stopped:
            logger.info("第一級已在分析之前停下，其餘 category 沒有文章，結束執行")
        else:
            logger.warning("所有 category 均無文章，結束執行")
        sys.exit(0)

    # KB MISS 提示 — 若有未知 FFXIV 術語，提醒使用者更新知識庫
    kb_misses = get_kb_miss_summary()
    if kb_misses:
        logger.warning("========== ⚠️  KB MISS 術語待審查 ==========")
        logger.warning("以下術語出現在 FFXIV 分析結果中但未收錄於 Supabase knowledge_base 表：")
        for term in kb_misses:
            logger.warning("  • %s", term)
        logger.warning("週報後的 auto-kb job 會替有把握的術語提出建議，用 scripts/kb_review.py 確認後才收錄；其餘請直接寫進 knowledge_base 表（auto_generated = false），不需要 PR。")
        logger.warning("==============================================")

    logger.info("========== 執行完成，共 %d 篇 ==========", len(all_analyzed))
    if failed:
        _exit_failed(failed)


def _exit_failed(failed: list) -> None:
    """有類別丟出例外時 exit 1，讓 Actions 的這一步標紅，後面的步驟照預設不跑。
    只記 log、照樣 exit 0 的話，寫入失敗要到讀回驗證才看得出來（交通週報 run 50717900367）。"""
    logger.error("[類別] %s 處理失敗，這次執行以失敗結束", "、".join(failed))
    sys.exit(1)


if __name__ == "__main__":
    main()
