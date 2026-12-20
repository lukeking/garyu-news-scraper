import logging
import os

logger = logging.getLogger(__name__)


class FFXIVCategory:
    name = "ffxiv"
    content_type = "ffxiv"
    llm_stage = "FFXIV 分析"  # analyze() 呼叫生成式 LLM；不發布的第一級在這一步之前停下
    max_articles = 30
    output_dir = "pages/ffxiv"
    site_url = os.environ.get("FFXIV_SITE_URL", "https://garyu-ffxiv-news.pages.dev")

    def collect(self) -> list:
        from src.collector import load_ffxiv_sources, collect_sources, forum_window_for_run
        sources = load_ffxiv_sources()
        window = forum_window_for_run()  # 一次收集算一次、印一行；每個論壇版都用它（contracts/forum-window.md）
        return collect_sources([{**s, "forum_window": window} if s.get("type") == "vb_forum" else s for s in sources])

    def filter(self, raw: list) -> list:
        from src.filter import ffxiv_rank_key, freshness_filter, filter_and_deduplicate, game_deduplicate
        from src.pipeline_config import load_pipeline_config
        from src.storage import get_existing_title_fingerprints, is_configured
        for source in dict.fromkeys(a.get("source", "") for a in raw if "source_weight" not in a):
            logger.warning("%s: 未設 weight，排在最後", source)
        existing_fps: set = set()
        if is_configured():
            try:
                existing_fps = get_existing_title_fingerprints()
            except Exception as e:
                logger.warning("[%s] 跨週指紋查詢失敗，略過：%s", self.name, e)
        after_freshness = freshness_filter(raw, existing_fps)
        # 兩個去重步驟都留先出現的那份，所以先依排序鍵排好，重複時留下的才是權重高的
        ranked = sorted(after_freshness, key=ffxiv_rank_key)
        after_dedup = filter_and_deduplicate(ranked)
        config = load_pipeline_config()
        return game_deduplicate(after_dedup, config)

    def analyze(self, articles: list) -> list:
        from src.analyzer import analyze_all
        return analyze_all(articles)

    def publish(self, articles: list) -> str:
        from src.publisher import publish
        return publish(
            articles,
            output_dir=self.output_dir,
            site_url=self.site_url,
            feed_title="最終幻想XIV 週報",
            feed_description="每週自動彙整 FFXIV 遊戲相關資訊，含 AI 摘要與重點分析",
        )
