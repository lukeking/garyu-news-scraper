"""
collector.py
抓取多來源新聞：台灣機車交通（traffic）和 FFXIV 遊戲資訊（ffxiv）
來源分別由 config/sources_traffic.yml 和 config/sources_ffxiv.yml 設定。
支援的 type：rss、web、html_patch、html_forum
"""

import re
import calendar
import feedparser
import requests
import yaml
from bs4 import BeautifulSoup
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse, urljoin
import time
import logging
import os

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; GaryuNewsBot/1.0; +mailto:lukeking0325@gmail.com)",
    "Accept-Language": "zh-TW,zh;q=0.9",
}

MOTORCYCLE_KEYWORDS = [
    "機車", "摩托車", "重機", "白牌", "紅牌", "黃牌",
    "gogoro", "電動機車", "考照", "機車路權",
    "機車事故", "騎士", "機車違規", "機車新制",
    "普通重型", "大型重型",
]

DAYS_BACK = 7
CUTOFF = datetime.now(timezone.utc) - timedelta(days=DAYS_BACK)

_CONFIG_DIR = os.path.join(os.path.dirname(__file__), "..", "config")
SOURCES_FILE = os.path.join(_CONFIG_DIR, "sources_traffic.yml")
FFXIV_SOURCES_FILE = os.path.join(_CONFIG_DIR, "sources_ffxiv.yml")

_THREAD_HREF_PATTERN = re.compile(r"threads/\d+")


# ── 設定載入 ──────────────────────────────────────────────────

def load_sources() -> list:
    if not os.path.exists(SOURCES_FILE):
        raise FileNotFoundError(
            f"找不到 {SOURCES_FILE}。"
            "請確認 GitHub Variable SOURCES_TRAFFIC_YML 有設定，"
            "且執行它的 workflow 有寫入該檔案的步驟。"
        )
    with open(SOURCES_FILE, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    sources = [s for s in config.get("sources", []) if s.get("enabled", True)]
    logger.info("載入 %d 個啟用交通來源", len(sources))
    return sources


def load_ffxiv_sources() -> list:
    """
    載入 FFXIV 來源設定。
    優先讀 config/sources_ffxiv.yml；若檔案不存在但 SOURCES_FFXIV_YML 環境變數有值，
    則先寫入檔案再載入。兩者皆無時回傳空列表（不中斷流程）。
    """
    env_content = os.environ.get("SOURCES_FFXIV_YML", "").strip()
    if env_content and not os.path.exists(FFXIV_SOURCES_FILE):
        try:
            os.makedirs(os.path.dirname(FFXIV_SOURCES_FILE), exist_ok=True)
            with open(FFXIV_SOURCES_FILE, "w", encoding="utf-8") as f:
                f.write(env_content)
            logger.info("SOURCES_FFXIV_YML 已寫入 %s", FFXIV_SOURCES_FILE)
        except OSError as e:
            logger.warning("無法寫入 %s：%s", FFXIV_SOURCES_FILE, e)

    if not os.path.exists(FFXIV_SOURCES_FILE):
        logger.warning("找不到 FFXIV 來源設定（%s），略過 FFXIV 收集", FFXIV_SOURCES_FILE)
        return []

    with open(FFXIV_SOURCES_FILE, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    sources = [s for s in config.get("sources", []) if s.get("enabled", True)]
    logger.info("載入 %d 個啟用 FFXIV 來源", len(sources))
    return sources


# ── 共用工具 ──────────────────────────────────────────────────

def _is_recent(entry, days_back: int | None = None) -> bool:
    cutoff = CUTOFF if days_back is None else (
        datetime.now(timezone.utc) - timedelta(days=days_back)
    )
    for attr in ("published_parsed", "updated_parsed"):
        t = getattr(entry, attr, None)
        if t:
            try:
                dt = datetime(*t[:6], tzinfo=timezone.utc)
                return dt >= cutoff
            except Exception:
                pass
    return False


def _clean_summary(raw: str) -> str:
    """RSS summaries (notably Google News) wrap text in <a> tags and use entities
    like &nbsp;. Strip tags and decode entities before truncating, so the stored
    summary is plain text and a 500-char cut can't leave a half-open tag behind."""
    text = BeautifulSoup(raw or "", "html.parser").get_text(" ")
    return re.sub(r"\s+", " ", text).strip()[:500]


def _extract_image(entry) -> str:
    """Best-effort image URL from a feedparser entry. Checks Media RSS fields and
    enclosures first, then falls back to the first <img> in the summary/content HTML.
    Returns "" when the feed carries no image (e.g. Google News)."""
    for key in ("media_thumbnail", "media_content"):
        for m in entry.get(key, []) or []:
            url = (m.get("url") or "").strip()
            if url.startswith("http"):
                return url
    for enc in entry.get("enclosures", []) or []:
        if str(enc.get("type", "")).startswith("image"):
            url = (enc.get("href") or enc.get("url") or "").strip()
            if url.startswith("http"):
                return url
    html = entry.get("summary", "") or ""
    if not html:
        try:
            html = (entry.get("content") or [{}])[0].get("value", "")
        except (IndexError, AttributeError):
            html = ""
    if html:
        img = BeautifulSoup(html, "html.parser").find("img")
        src = (img.get("src", "").strip() if img else "")
        if src.startswith("http"):
            return src
    return ""


def _entry_to_dict(entry, source_name: str, content_type: str = "traffic") -> dict:
    pub = ""
    if entry.get("published_parsed"):
        ts = calendar.timegm(entry["published_parsed"])
        pub = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
    elif entry.get("published"):
        pub = entry["published"]
    return {
        "title": entry.get("title", "").strip(),
        "link": entry.get("link", "").strip(),
        "summary": _clean_summary(entry.get("summary", "")),
        "source": source_name,
        "published": pub,
        "content_type": content_type,
        "image": _extract_image(entry),
    }


def _fetch_rss_bytes(url: str) -> bytes:
    """用 requests 完整下載 RSS，再交給 feedparser 解析，避免 IncompleteRead。
    遇到 429 時依 Retry-After（或指數退避）重試，最多 3 次。"""
    rss_headers = {
        "User-Agent": "GaryuNewsBot/1.0 (+mailto:lukeking0325@gmail.com)",
        "Accept": "application/rss+xml, application/xml, text/xml, */*",
        "Accept-Encoding": "gzip, deflate",
    }
    for attempt in range(3):
        resp = requests.get(url, headers=rss_headers, timeout=20)
        if resp.status_code == 429:
            wait = int(resp.headers.get("Retry-After", 2 ** (attempt + 2)))
            logger.warning("429 from %s，%d 秒後重試（第 %d 次）", url, wait, attempt + 1)
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp.content
    resp.raise_for_status()
    return resp.content


def _abs_url(href: str, base_url: str) -> str:
    """將相對路徑轉為絕對 URL。"""
    return urljoin(base_url, href)


# ── YouTube ヘルパー ──────────────────────────────────────────

def _parse_iso8601_duration(duration: str) -> int:
    """Parse an ISO 8601 duration string (e.g. 'PT1M30S') and return total seconds."""
    import re as _re
    m = _re.match(
        r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?",
        duration or "",
    )
    if not m:
        return 0
    days, hours, minutes, seconds = (int(v or 0) for v in m.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def _build_youtube_client():
    """Return a YouTube Data API v3 resource, or None if the key is missing."""
    api_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not api_key:
        logger.error("[youtube] YOUTUBE_API_KEY 未設定，略過所有 YouTube 來源")
        return None
    try:
        from googleapiclient.discovery import build
        return build("youtube", "v3", developerKey=api_key, cache_discovery=False)
    except Exception as e:
        logger.error("[youtube] 無法建立 API 客戶端：%s", e)
        return None


# ── 來源失敗統計（GNS-015）────────────────────────────────────
# 各 fetcher 在「這個來源抓不到」的路徑記一筆；collect_sources 每次開頭清空、收尾印彙總。
_failed_sources: list = []
_attempted_sources = 0

SOURCE_FAILURE_LIMIT = 0.5


def _mark_failed(name: str) -> None:
    _failed_sources.append(name)


def last_collect_failures() -> tuple:
    """最近一次 collect_sources 的 (失敗來源名單, 嘗試的來源數)。"""
    return list(_failed_sources), _attempted_sources


def too_many_source_failures(failed: int, attempted: int) -> bool:
    """失敗比例超過一半（09-30 量 35 個 daily run：平常最多 2 個來源失敗，現行 30 個啟用來源下是 6.7%；09-13 事故是 Google News 全數 503）。"""
    return attempted > 0 and failed / attempted > SOURCE_FAILURE_LIMIT


def _flag_parsed_zero(name: str, count: int) -> None:
    """回 200 但 selector 對到 0 個節點＝來源失敗（015 FR-007）；在任何篩選之前呼叫，篩選後才變 0 的不算。"""
    if count == 0:
        logger.warning("%s: 回 200 但解析出 0 項（selector 可能失效）", name)
        _mark_failed(name)


# ── 各 type 抓取函式 ──────────────────────────────────────────

def _fetch_rss(source: dict) -> list:
    name = source["name"]
    url = source["url"]
    content_type = source.get("content_type", "traffic")
    articles = []
    try:
        raw = _fetch_rss_bytes(url)
        feed = feedparser.parse(raw)
        lookback_days = source.get("lookback_days")
        for entry in feed.entries:
            if content_type == "traffic" and not _is_recent(entry, lookback_days):
                continue
            title = entry.get("title", "")
            summary = entry.get("summary", "")
            is_google_news = "news.google.com" in url
            text = (title + summary).lower()
            if content_type == "ffxiv" or is_google_news or any(kw in text for kw in MOTORCYCLE_KEYWORDS):
                articles.append(_entry_to_dict(entry, name, content_type))
        logger.info("%s: %d 筆", name, len(articles))
    except Exception as e:
        logger.warning("%s 失敗: %s", name, e)
        _mark_failed(name)
    return articles


def _fetch_web(source: dict) -> list:
    name = source["name"]
    url = source["url"]
    max_items = source.get("max_items", 10)
    content_type = source.get("content_type", "traffic")
    articles = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        soup = BeautifulSoup(resp.text, "lxml")
        count = 0
        for a in soup.select("a[href]"):
            title = a.get_text(strip=True)
            if len(title) < 5:
                continue
            if any(kw in title for kw in MOTORCYCLE_KEYWORDS):
                href = _abs_url(a["href"], url)
                articles.append({
                    "title": title,
                    "link": href,
                    "summary": f"{name} 官方公告",
                    "source": name,
                    "published": "",
                    "content_type": content_type,
                })
                count += 1
                if count >= max_items:
                    break
        logger.info("%s: %d 筆公告", name, len(articles))
    except Exception as e:
        logger.warning("%s 失敗: %s", name, e)
        _mark_failed(name)
    return articles


def _fetch_html_patch(source: dict) -> list:
    """
    抓取 Lodestone 風格的靜態新聞列表頁面。
    使用 source["selector"] CSS selector 定位每則新聞的外層容器，
    再用 title_selector 取標題文字，並跟蹤第一個 <a> 取連結。
    """
    name = source["name"]
    url = source["url"]
    selector = source.get("selector", "a")
    title_selector = source.get("title_selector", "a")
    max_items = source.get("max_items", 10)
    content_type = source.get("content_type", "ffxiv")
    date_pattern = source.get("date_pattern")
    exclude_prefixes = tuple(source.get("exclude_title_prefixes") or ())
    articles = []
    out_of_window = excluded = 0
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        items = soup.select(selector)
        _flag_parsed_zero(name, len(items))
        for item in items:
            title_el = item.select_one(title_selector) or item.select_one("a")
            if not title_el:
                continue
            title = title_el.get_text(strip=True)
            if len(title) < 3:
                continue
            if title.startswith(exclude_prefixes):
                excluded += 1
                continue
            published = ""
            if date_pattern:
                # 找不到發布時間就證明不了在窗口內，當窗口外（015 FR-006）
                m = re.search(date_pattern, str(item))
                pub = datetime.fromtimestamp(int(m.group(1)), tz=timezone.utc) if m else None
                if pub is None or pub < CUTOFF:
                    out_of_window += 1
                    continue
                published = pub.isoformat()
            link_el = item.select_one("a") or title_el
            href = link_el.get("href", "") if link_el else ""
            href = _abs_url(href, url)
            articles.append({
                "title": title,
                "link": href,
                "summary": "",
                "source": name,
                "published": published,
                "content_type": content_type,
            })
            if len(articles) >= max_items:
                break
        if date_pattern or exclude_prefixes:
            logger.info("%s: 解析 %d 則、收進 %d 則（窗口外 %d、排除 %d）",
                        name, len(items), len(articles), out_of_window, excluded)
        if source.get("detail_selector"):
            for article in articles:
                article["summary"] = _fetch_patch_detail(source, article)
        logger.info("%s: %d 筆", name, len(articles))
    except Exception as e:
        logger.warning("%s 失敗: %s", name, e)
        _mark_failed(name)
    return articles


def _fetch_patch_detail(source: dict, article: dict) -> str:
    """收進的一則 → 詳細頁 detail_selector 節點的文字（截到 max_chars）；抓不到回 "" 並印原因。"""
    selector = source["detail_selector"]
    time.sleep(1)
    try:
        resp = requests.get(article["link"], headers=HEADERS, timeout=15)
        resp.raise_for_status()
    except Exception as e:
        reason = str(e)
    else:
        node = BeautifulSoup(resp.text, "lxml").select_one(selector)
        if node:
            text = re.sub(r"\s+", " ", node.get_text(" ")).strip()
            return text[:source.get("max_chars", 2000)]
        reason = f"找不到 {selector}"
    logger.warning("%s: %s 詳細頁抓不到（%s），只用標題", source["name"], article["title"], reason)
    return ""


def _fetch_html_forum(source: dict) -> list:
    """
    抓取 vBulletin 討論板的帖子列表（僅標題+連結）。
    完整內文需登入，因此摘要固定設為 "[JP Forum] {標題}"。
    自動過濾不符合 threads/[ID]-[SLUG] 格式的連結。
    """
    name = source["name"]
    url = source["url"]
    max_items = source.get("max_items", 15)
    content_type = source.get("content_type", "ffxiv")
    articles = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        seen_links: set = set()
        threads = [a for a in soup.find_all("a", href=True) if _THREAD_HREF_PATTERN.search(a["href"])]
        _flag_parsed_zero(name, len(threads))
        for a in threads:
            href = a["href"]
            title = a.get_text(strip=True)
            if len(title) < 3:
                continue
            href = _abs_url(href, url)
            base_href = href.split("?")[0].split("#")[0]
            if base_href in seen_links:
                continue
            seen_links.add(base_href)
            articles.append({
                "title": title,
                "link": href,
                "summary": f"[JP Forum] {title}",
                "source": name,
                "published": "",
                "content_type": content_type,
            })
            if len(articles) >= max_items:
                break
        logger.info("%s: %d 筆討論串", name, len(articles))
    except Exception as e:
        logger.warning("%s 失敗: %s", name, e)
        _mark_failed(name)
    return articles


def _fetch_transcript(video_id: str, title: str, description: str) -> str:
    """
    Attempt transcript extraction via youtube-transcript-api; fall back to title+description.
    Cloud IPs (GitHub Actions) are blocked by YouTube, so the fallback is the normal path there.
    """
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        segments = YouTubeTranscriptApi().fetch(video_id, languages=["zh-TW", "zh", "en", "ja"])
        text = " ".join(s.text for s in segments)[:4000]
        logger.info("[youtube] 逐字稿取得成功：%s", title[:50])
        return text
    except Exception:
        pass

    logger.warning("[youtube] 逐字稿無法取得，使用標題+描述：%s", title[:50])
    return title + "\n" + description[:500]


def _fetch_youtube(source: dict) -> list:
    """Fetch recent uploads from a YouTube channel and return article dicts."""
    name = source["name"]
    channel_id = source.get("channel_id", "")
    max_items = source.get("max_items", 5)
    lookback_days = source.get("lookback_days", 2)

    if not channel_id:
        logger.warning("[youtube] %s: channel_id 未設定，略過", name)
        _mark_failed(name)
        return []

    youtube = _build_youtube_client()
    if youtube is None:
        _mark_failed(name)
        return []

    cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    articles = []

    try:
        from googleapiclient.errors import HttpError

        # Resolve handle (@name) to a UC... channel ID (1 quota unit)
        if channel_id.startswith("@"):
            ch_resp = (
                youtube.channels()
                .list(forHandle=channel_id, part="id")
                .execute()
            )
            items_ch = ch_resp.get("items", [])
            if not items_ch:
                logger.warning("[youtube] %s: 找不到 handle %s 對應的頻道", name, channel_id)
                return []
            channel_id = items_ch[0]["id"]
            logger.info("[youtube] %s: handle %s → %s", name, source.get("channel_id"), channel_id)

        # Uploads playlist ID = "UU" + channel_id[2:]
        playlist_id = "UU" + channel_id[2:]

        # Step 1: fetch playlist items (1 quota unit)
        pl_resp = (
            youtube.playlistItems()
            .list(playlistId=playlist_id, part="snippet", maxResults=max_items)
            .execute()
        )
        items = pl_resp.get("items", [])

        # Filter by publish date and collect video IDs
        video_ids = []
        for item in items:
            published_str = item["snippet"].get("publishedAt", "")
            try:
                pub_dt = datetime.fromisoformat(published_str.replace("Z", "+00:00"))
            except Exception:
                continue
            if pub_dt < cutoff:
                continue
            vid = item["snippet"]["resourceId"]["videoId"]
            video_ids.append(vid)

        if not video_ids:
            logger.info("[youtube] %s: lookback_days=%d 內無新影片", name, lookback_days)
            return []

        # Step 2: fetch duration + snippet for each video (1 unit per call)
        vids_resp = (
            youtube.videos()
            .list(id=",".join(video_ids), part="contentDetails,snippet")
            .execute()
        )

        for item in vids_resp.get("items", []):
            video_id = item["id"]
            snippet = item["snippet"]
            duration_str = item["contentDetails"].get("duration", "PT0S")

            # Skip Shorts (≤ 60 seconds)
            if _parse_iso8601_duration(duration_str) <= 60:
                logger.debug("[youtube] 略過 Short：%s", snippet.get("title", ""))
                continue

            title = snippet.get("title", "").strip()
            description = snippet.get("description", "").strip()
            published_at = snippet.get("publishedAt", "")
            video_url = f"https://www.youtube.com/watch?v={video_id}"

            # Step 3: attempt transcript extraction; fall back to title + description
            summary = _fetch_transcript(video_id, title, description)

            articles.append({
                "title": title,
                "link": video_url,
                "summary": summary,
                "source": name,
                "published": published_at,
                "content_type": "traffic",
                "source_type": "youtube",
            })

        logger.info("[youtube] %s: %d 筆", name, len(articles))

    except Exception as e:
        try:
            from googleapiclient.errors import HttpError as _HttpError
            if isinstance(e, _HttpError) and e.status_code in (403, 429):
                logger.error("[youtube] %s: API 配額已耗盡（%s），略過此來源", name, e.status_code)
                _mark_failed(name)
                return []
        except ImportError:
            pass
        logger.warning("[youtube] %s 失敗：%s", name, e)
        _mark_failed(name)

    return articles


# ── vBulletin 論壇（spec 015）──────────────────────────────────

JST = timezone(timedelta(hours=9))
_VB_RSS_LIMIT = 15
_VB_TIME_PATTERN = re.compile(
    r"(?P<day>Today|Yesterday|(?P<month>\d{2})-(?P<mday>\d{2})-(?P<year>\d{4}))"
    r"\s+(?P<hour>\d{1,2}):(?P<minute>\d{2})\s*(?P<ampm>[AP]M)"
)
_VB_PAGE_PATTERN = re.compile(r"Page (\d+) of \d+")
_VB_POST_ID_PATTERN = re.compile(r"post_(\d+)")
_VB_THREAD_ID_PATTERN = re.compile(r"threads/(\d+)")


FORUM_WEEKDAY_ENV = "FFXIV_FORUM_WINDOW_WEEKDAY"
FORUM_START_ENV = "FFXIV_FORUM_WINDOW_START"
_WEEKDAY_NAMES = "一二三四五六日"


def _forum_window(now: datetime | None = None, weekday: int = 0, floor: datetime | None = None) -> tuple:
    """［終點 − 7 天, 終點），終點＝現在或之前最近的「排程那一天」00:00 UTC；有下限且比較晚時起點＝下限。
    預設（週一、沒有下限）＝ spec 015 R1 的 ISO 週窗口；起點不早於終點時窗口是空的（contracts/forum-window.md）。"""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    end = (now - timedelta(days=(now.weekday() - weekday) % 7)).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=7)
    return (max(start, floor) if floor else start), end


def _parse_forum_start(value: str) -> datetime | None:
    """補零、ASCII 數字的 YYYY-MM-DD → 當天 00:00 UTC；形狀不對或沒有那一天回 None。"""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def forum_window_settings() -> tuple:
    """讀論壇窗口的兩個設定 →（排程那一天 0～6, 起點下限或 None）；沒設、空字串或只有空白用預設。
    不合法就丟錯、不退回預設：main() 在收集之前呼叫，逐類別的 try 吞不到（contracts/forum-window.md）。"""
    raw_day, raw_start = os.environ.get(FORUM_WEEKDAY_ENV), os.environ.get(FORUM_START_ENV)
    day, start = (raw_day or "").strip(), (raw_start or "").strip()
    if day and not re.fullmatch(r"[0-6]", day):
        raise ValueError(f"{FORUM_WEEKDAY_ENV} 的值不合法：{raw_day!r}；要 0～6 的整數（0＝週一……6＝週日），沒設或空字串是 0")
    floor = _parse_forum_start(start) if start else None
    if start and floor is None:
        raise ValueError(f"{FORUM_START_ENV} 的值不合法：{raw_start!r}；要 YYYY-MM-DD 的日期，沒設或空字串是沒有下限")
    return int(day or 0), floor


def forum_window_for_run(now: datetime | None = None) -> tuple:
    """一次 FFXIV 收集用的論壇窗口：讀設定、算一次、印一行（契約的兩句），每個論壇版都用回傳的這一個。"""
    weekday, floor = forum_window_settings()
    start, end = _forum_window(now, weekday, floor)
    if start >= end:
        logger.info("論壇窗口是空的：起點下限 %s 不早於終點 %s，這次不收論壇", f"{floor:%Y-%m-%d}", end.isoformat())
    else:
        logger.info("論壇窗口：[%s, %s)（以週%s為界，起點下限 %s）", start.isoformat(), end.isoformat(),
                    _WEEKDAY_NAMES[weekday], f"{floor:%Y-%m-%d}" if floor else "無")
    return start, end


def _parse_vb_time(text: str, now: datetime | None = None) -> datetime | None:
    """span.date 的日本時間 → UTC；Today／Yesterday 以「現在」的日本日期為準。解析不出回 None，不猜。"""
    m = _VB_TIME_PATTERN.fullmatch((text or "").strip())
    if not m or not 1 <= int(m["hour"]) <= 12:
        return None
    hour = int(m["hour"]) % 12 + (12 if m["ampm"] == "PM" else 0)
    try:
        if m["year"]:
            day = datetime(int(m["year"]), int(m["month"]), int(m["mday"])).date()
        else:
            day = (now or datetime.now(timezone.utc)).astimezone(JST).date()
            day -= timedelta(days=1 if m["day"] == "Yesterday" else 0)
        local = datetime(day.year, day.month, day.day, hour, int(m["minute"]), tzinfo=JST)
    except ValueError:
        return None
    return local.astimezone(timezone.utc)


def _parse_vb_page(html: str, thread_url: str, now: datetime | None = None) -> tuple:
    """討論串的一頁 → (回覆清單, 前一頁網址或 None)。每則回覆：id、time（解析不出為 None）、raw_time、text。"""
    soup = BeautifulSoup(html, "lxml")
    posts = []
    for li in soup.select("li[id^=post_]"):
        m = _VB_POST_ID_PATTERN.fullmatch(li.get("id", ""))
        if not m:
            continue
        date_el = li.select_one("span.date")
        body = li.select_one("[id^=post_message_]")
        raw_time = date_el.get_text(" ", strip=True) if date_el else ""
        posts.append({
            "id": int(m.group(1)),
            "time": _parse_vb_time(raw_time, now),
            "raw_time": raw_time,
            "text": re.sub(r"\s+", " ", body.get_text(" ") if body else "").strip(),
        })
    page_text = soup.find(string=_VB_PAGE_PATTERN)
    page = int(_VB_PAGE_PATTERN.search(page_text).group(1)) if page_text else 1
    return posts, (f"{thread_url}/page{page - 1}" if page > 1 else None)


def _merge_vb_replies(replies: list, max_replies: int, max_chars: int) -> tuple:
    """依時間由舊到新、每則前標日本時間；超過 max_replies 丟最舊的，超過 max_chars 也從最舊的整則丟（新的優先）。"""
    replies = sorted(replies, key=lambda r: (r["time"], r["id"]))[-max_replies:]
    blocks, total = [], -1
    for r in reversed(replies):
        block = f"[{r['time'].astimezone(JST):%m/%d %H:%M}] {r['text']}"
        if blocks and total + 1 + len(block) > max_chars:
            break
        blocks.append(block)
        total += 1 + len(block)
    return "\n".join(reversed(blocks))[:max_chars], len(blocks)


def _collect_vb_thread(source: dict, entry, last: datetime, window: tuple, now: datetime) -> dict | None:
    """一串 → 窗口內回覆合成的一篇；頁面出問題時退回 RSS 最後一則；窗口內 0 則回 None。"""
    max_pages = source.get("max_pages", 3)
    max_replies = source.get("max_replies", 20)
    max_chars = source.get("max_chars", 6000)
    start, end = window
    title = entry.get("title", "").strip()
    label = f"{source['name']}: {title[:30]}"
    thread_url = entry.get("id", "")
    thread_id = _VB_THREAD_ID_PATTERN.search(thread_url).group(1)
    replies, pages, reason, url = [], 0, None, entry.get("link", "")
    while url:
        time.sleep(1)
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15)
            resp.raise_for_status()
        except Exception as e:
            reason = f"討論串頁面請求失敗（{e}）"
            break
        pages += 1
        posts, prev_url = _parse_vb_page(resp.text, thread_url, now)
        unparsed = [p for p in posts if p["time"] is None]
        if not posts or unparsed:
            reason = f"回覆時間解析不出來（{unparsed[0]['raw_time']}）" if posts else "頁面解析不到回覆"
            break
        replies = [p for p in posts if start <= p["time"] < end] + replies
        if min(p["time"] for p in posts) < start or len(replies) >= max_replies or not prev_url:
            break
        if pages >= max_pages:
            logger.info("%s 翻到上限 %d 頁仍未到窗口起點，可能還有更早的回覆沒收", label, pages)
            break
        url = prev_url
    if reason:
        in_window = last < end
        logger.warning("%s %s，退回 RSS 最後一則%s", label, reason, "" if in_window else "，但它不在窗口內，這串略過")
        html = (entry.get("content") or [{}])[0].get("value", "")
        text = re.sub(r"\s+", " ", BeautifulSoup(html, "html.parser").get_text(" ")).strip()
        replies = [{"id": 0, "time": last, "text": text}] if in_window else []
    summary, kept = _merge_vb_replies(replies, max_replies, max_chars)
    logger.info("%s 窗口內 %d 則、收 %d 則、翻 %d 頁", label, len(replies), kept, pages)
    if not replies:
        return None
    newest = max(replies, key=lambda r: (r["time"], r["id"]))
    if reason:
        epoch = int(last.timestamp())
        link, key = f"{thread_url}?lastpost={epoch}", f"forum:{thread_id}:t{epoch}"
    else:
        link, key = f"{thread_url}?p={newest['id']}", f"forum:{thread_id}:{newest['id']}"
    return {
        "title": title,
        "link": link,
        "summary": summary,
        "source": source["name"],
        "published": newest["time"].isoformat(),
        "content_type": source.get("content_type", "ffxiv"),
        "dedup_key": key,
    }


def _fetch_vb_forum(source: dict, now: datetime | None = None) -> list:
    """vBulletin 論壇版：RSS（依最後回覆排序）裡最後回覆在窗口內的串，各自把窗口內的回覆合成一篇。
    窗口是 FFXIV collect() 放進 source["forum_window"] 的那一個（一次收集一個），沒放就照預設；空窗口不發請求。"""
    name = source["name"]
    now = now or datetime.now(timezone.utc)
    window = source.get("forum_window")
    if window is None:
        window = _forum_window(now)
        logger.info("%s: 沒有收到這次收集的論壇窗口，照預設（以週一為界、沒有下限）", name)
    articles = []
    if window[0] >= window[1]:
        logger.info("%s: 0 筆", name)
        return articles
    try:
        entries = feedparser.parse(_fetch_rss_bytes(source["url"])).entries
        last_times = [
            datetime.fromtimestamp(calendar.timegm(e["published_parsed"]), tz=timezone.utc)
            if e.get("published_parsed") else None
            for e in entries
        ]
        oldest = last_times[_VB_RSS_LIMIT - 1] if len(entries) >= _VB_RSS_LIMIT else None
        if oldest and oldest >= window[0]:
            logger.warning("%s: 回滿 %d 串且最舊一串仍在窗口內，可能有串被截掉（最舊 %s）",
                           name, _VB_RSS_LIMIT, oldest.isoformat())
        for entry, last in zip(entries, last_times):
            if last is None or last < window[0]:
                continue
            article = _collect_vb_thread(source, entry, last, window, now)
            if article:
                articles.append(article)
        logger.info("%s: %d 筆", name, len(articles))
    except Exception as e:
        logger.warning("%s 失敗: %s", name, e)
        _mark_failed(name)
    return articles


# ── 主入口 ────────────────────────────────────────────────────

FETCHERS = {
    "rss": _fetch_rss,
    "web": _fetch_web,
    "html_patch": _fetch_html_patch,
    "html_forum": _fetch_html_forum,
    "youtube": _fetch_youtube,
    "vb_forum": _fetch_vb_forum,
}


def collect_sources(sources: list) -> list:
    global _attempted_sources
    _failed_sources.clear()
    _attempted_sources = 0
    all_articles = []
    for source in sources:
        stype = source.get("type", "")
        fetcher = FETCHERS.get(stype)
        if not fetcher:
            logger.warning("未知的 type: %s（來源：%s），跳過", stype, source.get("name"))
            continue
        _attempted_sources += 1
        articles = fetcher(source)
        # Stamp per-source config onto articles so downstream filters can honor
        # them: relevance_exempt bypasses the MUST_INCLUDE keyword gate, and
        # lookback_days tells the stale gate this source is already
        # freshness-gated at collection (_is_recent).
        if source.get("relevance_exempt"):
            for a in articles:
                a["relevance_exempt"] = True
        if source.get("lookback_days"):
            for a in articles:
                a["lookback_days"] = source["lookback_days"]
        # weight → source_weight：FFXIV 排序鍵用；沒寫的不蓋（排序當 0，FFXIV filter 印警告）
        if source.get("weight") is not None:
            for a in articles:
                a["source_weight"] = source["weight"]
        all_articles.extend(articles)
        time.sleep(1)
    logger.info("收集完成，共 %d 筆（去重前）", len(all_articles))
    names = "（" + "、".join(_failed_sources) + "）" if _failed_sources else ""
    logger.info("來源失敗：%d/%d%s", len(_failed_sources), _attempted_sources, names)
    return all_articles
