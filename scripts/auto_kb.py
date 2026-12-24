"""
Auto-KB expansion job.

Collects [[term]] markers from Supabase FFXIV articles, asks Gemini about unknown
ones in one batch call, stores answers in kb_review_queue awaiting confirmation;
never writes knowledge_base, and patches articles only with terms already in it.

Exits 0 on its own failures (logged, non-blocking). Dry run (spec 020): reads this run's FFXIV output, writes nothing; an unknown run mode fails.
"""
import json
import logging
import os
import re
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src import artifacts, run_mode, term_consistency

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger(__name__)

try:
    from dotenv import load_dotenv
    loaded = load_dotenv(override=False)
    if loaded:
        print("[dotenv] 已載入 .env（本機測試模式）", flush=True)
except ImportError:
    pass

MARKER_RE = re.compile(r"\[\[([^\]]+)\]\]")

# 標記了、但查證過**不是遊戲術語**的詞。
#
# 為什麼需要這個名單：auto_kb 每輪都會把未知詞送給 Gemini，而 Gemini 每輪都依 prompt
# 規則 2「沒把握就省略」正確地婉拒——於是這種詞永遠帶著括號留在文章裡，永遠算在
# 術語池中，**沒有任何出口**。2026-W19 的池子從 5 月躺到 8 月就是這樣來的。
# 池子的設計假設「未知 ＝ 待收錄」，但實際上有第三種狀態：根本不該被標記。
#
# ⚠️ 這裡只放**查證過確實不是術語**的詞，不要拿它當「Gemini 解不出來」的垃圾桶。
# 真的是術語但查不到譯名的（例如尚未在繁中版上線的任務名）該進 KB，不是進這裡。
IGNORED_MARKERS = {
    # 社群對某角色的俚稱，無官方譯名。上下文：「阿莉澤與 spiky boy 將作為夥伴」。
    "spiky boy",
    # LLM 用自己的話造的功能名，遊戲裡不存在這個東西。查過 Reddit 原文（1t2x42e）：
    # 討論到的是 New Game+、去宿屋看過場、Unending Codex 三者，沒有一個叫這個。
    "冒險筆記",
}

# 陸服詞 → **官方繁中**用詞的正規化表。
#
# 判準（Luke，2026-09-03）是**兩條**，不是一條：
#
# 1. **陸服詞 → 官方繁中：換。** 同一種語言、只是地區用語錯了，換過去讀者沒有損失。
# 2. **縮寫 → 全稱：不展開。** 這是不同的操作，而且會**損失**可讀性——對 FFXIV 玩家
#    來說 `FC`／`CF` 往往比官方全稱好讀。Luke 原話：「有些詞翻成繁中我反而會看不懂，
#    用英文字母縮寫才懂。」
#
# 每一條都附**逐字出處**，且出自 ffxiv.com.tw 官方頁面——社群慣用不算數，陸服維基更不算。
#
# ⚠️ **為什麼「不確定就別換」在這裡特別成立：這個改寫是單向的。** Step 5 直接覆寫
# `analysis`，`[[FC]]` 一旦變成 `公會`，標記就消失了，之後無法分辨這個「公會」原本是
# `FC`、`公會` 還是 `フリーカンパニー`。不換則隨時可以再換。所以拿不定主意時，
# 保留選擇權的那一邊嚴格佔優。
#
# ⚠️ 這張表在 Step 5 的 `replacement_map` 裡**排最後**，刻意贏過 KB 的 `known_jp`
# 與 `known_tw`——KB 有列把陸服詞當成譯名，照 KB 走等於把陸服詞寫進文章。
#
# ⚠️ **不要改成「把 known_jp / known_tw 的合併順序翻過來」**——該替代方案已否決。
# 那批 jp→tw 列多數是 `auto_generated=True`（LLM 寫的），而在正好這批樣本上正確率是
# 3 取 1（`地下城`→`迷宮` 對，`FC`→`部隊`、`CF`→`隨機任務` 都錯）。翻順序等於授權
# LLM 產生的列全面改寫文章正文；這張人工查證過的明示表才是那個決定。
#
# ── 刻意不在表裡的詞，以及各自的重開條件 ─────────────────────────────────
#
# `FC`／`CF`：**依規則 2 不展開。** 官方繁中查得到（`公會`／`任務搜尋器`，見下方
#   KB 附註），所以擋住它們的不是「查不到」而是規則 2。**重開條件：哪天讀到某個縮寫
#   覺得展開比較好，就把那一個加進來並附出處——不要整批展開。**
#   ⚠️ 目前 `[[FC]]`／`[[CF]]` 解析成 `FC`／`CF` 是靠 KB 的 `known_tw`
#   （id=95 `コンテンツファインダー→CF`、id=122 `フリーカンパニー→FC`）贏過
#   `known_jp`（id=147 `FC→公會`、id=150 `CF→任務搜尋器`，2026-09-03 已更正為官方
#   繁中）。**那兩列存官方全稱是刻意的**——KB 要回答「FC 是什麼意思」給 LLM 當語境，
#   和「文章正文顯示什麼」是兩件事。測試鎖住了這個行為。
#
# `極本`：**依規則 1 不換，因為查不到。** KB 第 144 列把它對到 `極神`，但官方繁中用的是
#   **前綴構詞**——「極 澤蓮尼亞殲滅戰」、「極 佐拉加殲滅戰」，而 `極神` 與 `極本` 在官方
#   補丁說明裡**都出現 0 次**。沒有官方單詞對應就不正規化。**重開條件：官方出現單詞用法。**
TW_NORMALISATION: dict[str, str] = {
    # 陸服詞。官方繁中補丁說明逐字：「追加全新迷宮挑戰「王城遺跡永護塔底」。」；
    # 該份補丁說明中「地下城」出現 0 次。
    # 來源 https://www.ffxiv.com.tw/web/special/patchnote_log/patch_7.2_notes.html
    "地下城": "迷宮",
}

SYSTEM_PROMPT = "你是 FFXIV 術語翻譯專家，專精繁體中文（台灣）玩家社群用語。"

# 規則 4 的 category 白名單：2026-08-31 對實際資料校準過一次。
#
# 校準前是 14 個值，而表裡有 21 個值在用——**但 LLM 從未違反過規則 4**：
# 46 列不合的全部 `auto_generated=0`，來自 spec 005 當初從 knowledge-base.md 遷移的
# 既有詞彙（45 列）＋當天手加的 `角色縮寫`（1 列）。所以問題不是「規則沒有執行者」，
# 是**分類法分家**：同一個概念兩套詞。最清楚的一對是 `地區`（白名單裡、0 列）
# vs `地點`（資料裡 2 列）；而 `職業縮寫` 有 23 列卻不在白名單，LLM 遇到職業縮寫
# 只能標成 `職業`，與那 23 列分岔。
#
# 所以修法是**補齊白名單**，不是刪掉規則 4——白名單是唯一讓 LLM 輸出保持一致的東西，
# 刪了它 LLM 會自由發明類別，分家只會更嚴重。（當天第一個念頭是刪掉它，已推翻。）
# `地區` 改成 `地點`：資料那側有列，改白名單比改資料便宜。
# `技能` 目前 0 列但是合理的類別，留著。
#
# ⚠️ 這條白名單**沒有執行者**（`_parse_answer` 只檢查是不是字串，DB 也無 constraint），
# `必須` 讀起來像契約但它只是對 LLM 的請求。要加 enum 檢查是另一件事，刻意未做——
# 目前 `category` 的唯一用途是 analyzer.py 把它渲染進餵給 LLM 的表格當語境，
# 沒有任何邏輯以它分支，所以一個沒見過的值不會壞掉任何東西，只會讓分類法更散。
USER_PROMPT_TMPL = """\
以下是尚未收錄於知識庫的 FFXIV 術語，請為每個術語提供繁體中文（台灣）翻譯。

規則：
1. 只回傳你有高把握的術語（來源：官方 TW 補丁說明 > TW 維基/社群慣用）
2. 對沒把握或資訊不足的術語，直接省略，不要猜測
3. 回傳嚴格 JSON 陣列格式，每個元素包含：jp_term, tw_term, en_term, category, notes, deviation_reason（選填，只在偏離已收錄詞根的譯法時）
4. category 必須是以下之一：遊戲、資料片、資料片縮寫、副本、副本縮寫、職能、職業、職業縮寫、技能、道具、裝備、貨幣、地點、系統、功能、功能縮寫、機制、角色、角色縮寫、魔物、任務、社交、公告、更新
5. 若無任何把握的術語，回傳空陣列 []
6. 日文全漢字的職業技能名，預設照用漢字、只改成繁體字形；有官方另譯時照官方

待翻譯術語（每行一個）：
{terms_list}

回傳格式範例：
[
  {{"jp_term": "暁月のフィナーレ", "tw_term": "曉月", "en_term": "Endwalker", "category": "資料片", "notes": "6.0（2021）"}}
]
"""

# 這支送出的 Gemini 請求數（spec 020 FR-009）：每次 req.post 之前加一，重試也算
_CALL_COUNTS = {"generative": 0}
# 不發布的第二級：讀這次 FFXIV 分析輸出的檔，會寫入的條目寫進另一個檔，兩個都在 ANALYSIS_OUTPUT_DIR
_FFXIV_OUTPUT_FILE = "ffxiv_articles.json"
_ENTRIES_FILE = "auto_kb_entries.json"
# call_gemini 送出的輸出上限與 timeout；_run 印的模型設定那一行讀同一組，印的就是送的
_MAX_OUTPUT_TOKENS = 4096
_TIMEOUT_SECONDS = 60

# kb_review_queue 的 status 與 origin，跟 migration 007 的 CHECK 相同（測試比對兩邊）
_UNRESOLVED, _SUGGESTED, _REJECTED = "unresolved", "suggested", "rejected"
_AUTO_KB, _MIGRATED = "auto_kb", "migrated"
QUEUE_STATUSES = (_UNRESOLVED, _SUGGESTED, _REJECTED)
QUEUE_ORIGINS = (_AUTO_KB, _MIGRATED)
_ANSWER_FIELDS = ("jp_term", "tw_term", "en_term", "category", "notes", "deviation_reason")


def call_gemini(terms: list[str], api_key: str, model_name: str, kb_rows: list[dict] | None = None) -> list[dict]:
    terms_list = "\n".join(terms)
    user_prompt = USER_PROMPT_TMPL.format(terms_list=terms_list)
    # 待翻譯術語含既有詞根（パーティリスト 含 パーティ）時，把詞根的譯法、使用情境與已知例外一起給模型
    bases = term_consistency.attached_bases(terms, kb_rows or [])
    user_prompt += term_consistency.base_terms_section(bases)
    logger.info("詞根段：附了 %d 個詞根（%d 個附了使用情境、%d 個附了已知例外）",
                len(bases), sum(bool(b.usage) for b in bases), sum(bool(b.exceptions) for b in bases))
    for b in bases:
        if not b.usage:
            logger.info("  • %s：沒附使用情境（%s）", b.jp, b.no_usage)

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}"
        f":generateContent"
    )
    headers = {"x-goog-api-key": api_key}
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": _MAX_OUTPUT_TOKENS},
    }

    for attempt in range(3):
        try:
            import requests as req
            _CALL_COUNTS["generative"] += 1
            resp = req.post(url, json=payload, headers=headers, timeout=_TIMEOUT_SECONDS)
            if resp.status_code >= 500:
                logger.warning("Gemini 回應 %d，第 %d 次重試", resp.status_code, attempt + 1)
                time.sleep(2 ** attempt)
                continue
            resp.raise_for_status()
            raw = resp.json()
            text = raw["candidates"][0]["content"]["parts"][0]["text"]
            # Strip markdown code fences if present
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
            return json.loads(text)
        except Exception as exc:
            logger.warning("Gemini 呼叫失敗（第 %d 次）：%s", attempt + 1, exc)
            if attempt < 2:
                time.sleep(2 ** attempt)

    logger.error("Gemini 所有重試均失敗，跳過本次 KB 擴充")
    return []


def _gemini_model_and_source() -> tuple[str, str]:
    """auto-KB 自己的模型變數優先；沒設或空字串退回 GEMINI_MODEL_NAME，再退回預設。回傳（模型, 讀到的變數名或「預設」）。"""
    for name in ("GEMINI_MODEL_AUTO_KB", "GEMINI_MODEL_NAME"):
        value = (os.environ.get(name) or "").strip()
        if value:
            return value, name
    return "gemini-2.5-flash", "預設"


def _gemini_model() -> str:
    """auto-KB 自己的模型變數優先；沒設或空字串退回 GEMINI_MODEL_NAME，再退回預設。"""
    return _gemini_model_and_source()[0]


_PAGE_ROWS = 1000


def _select_all(build, order_col: str) -> list[dict]:
    """逐頁讀到空頁為止：PostgREST 單次回傳有上限（預設 1000 列），超過的列不報錯就讀不到（GNS-20261201-31s）。"""
    rows: list[dict] = []
    while True:
        page = build().order(order_col).range(len(rows), len(rows) + _PAGE_ROWS - 1).execute().data or []
        if not page:
            return rows
        rows.extend(page)


def main() -> None:
    # 模式先驗：不認得的值在讀任何東西之前就丟錯
    mode = run_mode.current()
    if mode != run_mode.FORMAL:
        logger.info(run_mode.start_line())
    start = _CALL_COUNTS["generative"]
    try:
        if mode == run_mode.DRY_INPUT:
            logger.info(run_mode.stop_line("術語收錄"))
            return
        _run(mode)
    finally:
        line = run_mode.end_line(_CALL_COUNTS["generative"] - start, 0)
        if line:
            logger.info(line)


def _run(mode: str) -> None:
    dry = mode != run_mode.FORMAL
    url = (os.environ.get("SUPABASE_URL") or "").strip()
    key = (os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_KEY") or "").strip()
    gemini_api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    gemini_model, model_source = _gemini_model_and_source()
    # 完整模型 id 跟 GitHub Secrets 相同時會被遮罩，只印尾段（同 analyzer）
    logger.info("術語收錄的模型設定：模型尾段=%s，maxOutputTokens=%s，timeout=%s 秒（來源：%s）",
                gemini_model.rpartition("-")[-1], _MAX_OUTPUT_TOKENS, _TIMEOUT_SECONDS, model_source)

    if not url or not key:
        logger.error("SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY 未設定，中止")
        sys.exit(0)
    if not gemini_api_key:
        # ⚠️ 同一個形狀的閘：修補（Step 5）其實不需要 Gemini，所以嚴格說這道閘也會
        # 連帶擋掉修補。刻意保留 fail-fast——CI 一定會設這個 key，而缺 key 通常
        # 代表環境配錯，此時「安靜地只做一半」比中止更難察覺。要放寬的話改成
        # warning + 繼續即可，但那是獨立的決定。
        logger.error("GEMINI_API_KEY 未設定，中止")
        sys.exit(0)

    from supabase import create_client
    supabase = create_client(url, key)

    # Step 1 — load existing KB terms (both jp_term and tw_term)
    # tw_term is needed so [[Chinese term]] markers written by the pipeline
    # aren't mistakenly sent to Gemini as unknown Japanese terms.
    try:
        kb_rows = _select_all(
            lambda: supabase.table("knowledge_base").select("jp_term, tw_term, notes, auto_generated"), "jp_term"
        )
        existing_jp: set[str] = {str(r["jp_term"]) for r in kb_rows}
        # tw_term→tw_term map lets Step 5 strip brackets from [[TW term]] that are
        # already translated; value equals key because no further mapping is needed.
        known_tw: dict[str, str] = {str(r["tw_term"]): str(r["tw_term"]) for r in kb_rows}
        # jp_term→tw_term for the WHOLE KB: the only jp→tw source Step 5 patches from.
        # Without this a term added to the KB *after* its [[marker]] was written is
        # unfixable: Step 2 filters it out as "known" so Gemini never sees it again,
        # and Step 5 never had it in the map — the marker stays bracketed forever.
        # (Latent until 2026-08-31, when `ララ` was added by hand and became the first
        # instance. Measured then: 419 ffxiv articles, 4 bracketed markers, 1 stuck.)
        known_jp: dict[str, str] = {str(r["jp_term"]): str(r["tw_term"]) for r in kb_rows}
        existing_terms: set[str] = existing_jp | set(known_tw)
        logger.info("知識庫現有術語：%d 個（JP）＋ %d 個（TW）", len(existing_jp), len(known_tw))
    except Exception as exc:
        logger.error("無法讀取 knowledge_base 表格：%s", exc)
        sys.exit(0)

    # 讀不到佇列就不知道哪些詞已有建議或已駁回，同樣中止：不送模型、不修補
    try:
        queue_rows = _select_all(lambda: supabase.table("kb_review_queue").select("jp_term, status, origin"), "jp_term")
        queue: dict[str, dict] = {str(r["jp_term"]): r for r in queue_rows}
    except Exception as exc:
        logger.error("無法讀取 kb_review_queue 表格：%s", exc)
        sys.exit(0)

    # Step 2 — collect [[term]] misses from FFXIV articles
    # Fetch all FFXIV articles and filter for [[markers]] client-side;
    # supabase-py quotes column names in .like(), breaking JSONB cast syntax.
    if dry:
        article_rows = _analysis_output_rows()
    else:
        try:
            all_ffxiv = _select_all(
                lambda: supabase.table("articles").select("id, analysis").eq("content_type", "ffxiv"), "id"
            )
            article_rows = [r for r in all_ffxiv if "[[" in json.dumps(r.get("analysis") or {}, ensure_ascii=False)]
            logger.info("讀到 FFXIV 文章 %d 篇，其中帶標記 %d 篇", len(all_ffxiv), len(article_rows))
        except Exception as exc:
            logger.error("無法查詢 articles 表格：%s", exc)
            sys.exit(0)

    unknown_terms: dict[str, set] = {}  # 詞 -> 標記出現在哪幾篇（不發布的輸入沒有 id）
    for row in article_rows:
        text = json.dumps(row.get("analysis") or {}, ensure_ascii=False)
        for m in MARKER_RE.finditer(text):
            term = m.group(1).strip()
            if term not in existing_terms and term not in IGNORED_MARKERS:
                unknown_terms.setdefault(term, set()).add(row.get("id"))

    # ⚠️ 這裡曾經是 `sys.exit(0)`，而那讓 Step 5 的修補**永遠到不了**。
    # 起初無害：Step 5 只處理「本輪 Gemini 剛解出來的詞」，沒有未知詞就真的沒事做。
    # 但 Step 5 後來長出兩個獨立於 Gemini 的職責——修補全 KB 的 jp→tw、拆掉
    # IGNORED_MARKERS 的括號——而那兩者恰好會把未知集清空，於是它們自己觸發了
    # 這個早退，把自己關在門外。2026-08-31 實測：三個標記全部「已知或忽略」→
    # log 印「沒有未知術語需要解析，結束」→ 一列都沒被修補。
    # 所以未知集為空只該跳過 Gemini（Step 3/4），不該跳過修補（Step 5）。
    logger.info("發現未知術語 %d 個：%s", len(unknown_terms), ", ".join(sorted(unknown_terms)) or "（無）")
    decided = [queue[t]["status"] for t in unknown_terms if t in queue]
    to_send = sorted(t for t in unknown_terms if t not in queue or queue[t]["status"] == _UNRESOLVED)
    answers: list = []
    if not unknown_terms:
        if dry:
            logger.info("沒有未知術語需要解析，跳過 Gemini")
        else:
            logger.info("沒有未知術語需要解析，跳過 Gemini；Step 5 的修補仍會執行")
    elif not to_send:
        logger.info("未知術語都已有建議或已駁回，這一次不送模型")
    else:
        # Step 3 — call Gemini
        reply = call_gemini(to_send, gemini_api_key, gemini_model, kb_rows)
        if not isinstance(reply, list):
            logger.warning("模型的回答不是清單（%s），這一次沒有新建議", type(reply).__name__)
        elif not reply:
            logger.warning("模型沒有回答任何詞，這一次沒有新建議")
        else:
            answers = reply
    logger.info("略過送模型：已有建議 %d 個、已駁回 %d 個", decided.count(_SUGGESTED), decided.count(_REJECTED))
    logger.info("送模型 %d 個；模型回答 %d 個", len(to_send), len(answers))

    # Step 4 — store the answers as suggestions（MUST NOT 寫 knowledge_base，spec 024 FR-007）
    suggested: list[dict] = []
    malformed = 0
    for entry in answers:
        answer, problem = _parse_answer(entry)
        if answer is None:
            malformed += 1
            logger.warning("[KB AUTO-MISS] 格式不合，%s：%s", problem, entry)
            continue
        jp = answer["jp_term"]
        status = queue[jp]["status"] if jp in queue else _UNRESOLVED
        if jp in existing_terms:
            logger.info("術語 %s 已存在，跳過", jp)
            continue
        if status != _UNRESOLVED:
            logger.info("術語 %s %s，不覆寫", jp, "已駁回" if status == _REJECTED else "已有建議")
            continue
        if jp not in unknown_terms:
            logger.warning("術語 %s 不在這次送出的詞裡，仍存成建議", jp)
        if not dry:
            row = {
                "jp_term": jp,
                "status": _SUGGESTED,
                "suggested_tw": answer["tw_term"],
                "en_term": answer["en_term"],
                "category": answer["category"],
                "notes": answer["notes"],
                "deviation_reason": answer["deviation_reason"],
                "origin": _AUTO_KB,
                "article_ids": sorted(unknown_terms.get(jp, ())),
                "suggested_run": (os.environ.get("GITHUB_RUN_ID") or "").strip(),
                "updated_at": _now(),
            }
            try:
                supabase.table("kb_review_queue").upsert(row, on_conflict="jp_term").execute()
            except Exception as exc:
                logger.warning("無法寫入建議 %s：%s", jp, exc)
                continue
            logger.info("[KB AUTO] 新建建議：%s → %s", jp, answer["tw_term"])
        suggested.append(answer)
        queue[jp] = {"jp_term": jp, "status": _SUGGESTED, "origin": _AUTO_KB}

    if dry:
        logger.info("[不發布] 待確認：會新建建議 %d 個；格式不合略過 %d 個（逐項印原因）", len(suggested), malformed)
        # 偏離理由只進佇列，不進這個檔（research R4）；欄位照舊
        would_write = [
            {**{k: v for k, v in a.items() if k != "deviation_reason"}, "auto_generated": True} for a in suggested
        ]
        _report_would_write(mode, would_write, sorted(unknown_terms))
    else:
        logger.info("待確認：新建建議 %d 個；格式不合略過 %d 個（逐項印原因）", len(suggested), malformed)
    _report_base_term_consistency(suggested, known_jp)

    # Step 5 — inline re-resolution
    # replacement_map covers: (a) already-known tw→tw so [[TW term]] brackets get
    # stripped, (b) every KB jp→tw, so a confirmed term repairs markers written
    # before it existed, and (c) TW_NORMALISATION, merged LAST so it outranks every
    # KB-derived entry. This run's answers are NOT in it: they await confirmation.
    #
    # ⚠️ Merge order between known_jp and known_tw is load-bearing and deliberately
    # keeps known_jp FIRST, i.e. known_tw still wins on collisions. 25 strings are
    # both some row's jp_term and another row's tw_term; for 21 of them the jp row's
    # tw_term IS the string, so order cannot matter. The 4 that would change are
    # CF→隨機任務, FC→部隊, 地下城→迷宮, 極本→極神. Flipping the order was proposed
    # and is REJECTED: those jp→tw rows are largely auto_generated=True (LLM-written)
    # and on this very sample only 1 of 3 was correct, so flipping would grant
    # LLM-generated rows blanket authority to rewrite article text.
    # The content question those 4 raised is now ANSWERED, by hand and explicitly —
    # see TW_NORMALISATION at the top of this file: 地下城/FC/CF normalise to the
    # official TW word (sources cited there) and 極本 is deliberately excluded
    # because no official single-word equivalent exists. No longer an open question.
    # ignored 排在 known_* 之後：若某個詞同時出現在兩邊那是矛盾，以本檔明示的決定為準。
    # 值等於鍵 ＝ 只拆括號、保留原文（那些詞都嵌在句子裡，整段移除會讀不通）。
    ignored_map: dict[str, str] = {t: t for t in IGNORED_MARKERS}
    replacement_map: dict[str, str] = {
        **known_jp, **known_tw, **ignored_map, **TW_NORMALISATION,
    }
    all_miss_terms: dict[str, set] = {}  # 修補後仍未解的詞 -> 標記還在哪幾篇
    patched = 0

    for row in article_rows:
        text = json.dumps(row.get("analysis") or {}, ensure_ascii=False)
        replaced = False

        def replace_marker(m: re.Match) -> str:
            nonlocal replaced
            term = m.group(1).strip()
            if term in replacement_map:
                replaced = True
                return replacement_map[term]
            return m.group(0)

        patched_text = MARKER_RE.sub(replace_marker, text)

        if replaced and dry:
            patched += 1
        elif replaced:
            try:
                patched_analysis = json.loads(patched_text)
                article_id = row["id"]  # type: ignore[index]
                supabase.table("articles").update({"analysis": patched_analysis}).eq("id", article_id).execute()
                logger.info("文章 %s 已內聯修補術語", article_id)
                patched += 1
            except Exception as exc:
                logger.warning("無法更新文章 %s：%s", row["id"], exc)

        # collect still-unresolved terms in this article
        for m in MARKER_RE.finditer(patched_text):
            all_miss_terms.setdefault(m.group(1).strip(), set()).add(row.get("id"))

    # Step 6 — 未解的詞進佇列；已收錄的、標記已從所有文章消失的移出佇列
    # 遷移來的列只在它自己的詞進了術語庫才移除：只跟別列的譯名同字時，文章清單要留著（FR-014）
    in_kb = sorted(t for t, r in queue.items()
                   if t in existing_jp or (t in existing_terms and r["origin"] != _MIGRATED))
    if dry:
        logger.info("[不發布] 佇列：會寫入未解 %d 個（新增 %d 個）；會移除已收錄 %d 個，沒有寫入",
                    len(all_miss_terms), len(all_miss_terms.keys() - queue.keys()), len(in_kb))
        logger.info("[不發布] 佇列：標記已消失的詞這次不判斷，只讀了這一次的輸出，不是全部文章")
        logger.info(run_mode.skip_write_line("articles 的內聯修補", patched))
    else:
        just_suggested = {a["jp_term"] for a in suggested}
        still_open = {t: ids for t, ids in all_miss_terms.items() if t not in just_suggested}
        # 已有建議、已駁回與遷移來的列不因為標記消失而刪；已收錄的算在 in_kb，不重複算
        gone = sorted(t for t, r in queue.items() if r["status"] == _UNRESOLVED and r["origin"] == _AUTO_KB
                      and t not in all_miss_terms and t not in existing_terms)
        added = _record_unresolved(supabase, queue, still_open)
        removed = _remove_from_queue(supabase, in_kb, "已收錄")
        removed_gone = _remove_from_queue(supabase, gone, "標記已消失", status=_UNRESOLVED)
        logger.info("佇列：未解 %d 個（新增 %d 個）；移除已收錄 %d 個；移除標記已消失 %d 個",
                    len(all_miss_terms), added, removed, removed_gone)
        logger.info("修補：%d 篇（只用術語庫已有的詞）", patched)
    if all_miss_terms:
        logger.warning("========== ⚠️  KB AUTO-MISS 術語待審查 ==========")
        logger.warning("以下術語還沒有確認的譯名：")
        for t in sorted(all_miss_terms):
            logger.warning("  • %s", t)
        if dry:
            logger.warning("正式執行時這些術語會顯示於 FFXIV 頁面術語池，等待知識庫收錄。")
        else:
            logger.warning("術語已顯示於 FFXIV 頁面術語池，等待知識庫收錄。")
        logger.warning("==============================================")

    if dry:
        logger.info("Auto-KB 完成：沒有寫入術語庫與文章，%d 個術語仍待審查", len(all_miss_terms))
        return
    # 新增固定是 0：收錄要經確認（scripts/kb_review.py），這支不寫術語庫
    logger.info("Auto-KB 完成：新增 0 個術語，%d 個術語仍待審查", len(all_miss_terms))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_answer(entry) -> tuple[dict | None, str]:
    """模型回答的一項：回傳（各欄位的字串, ""）；格式不合時回傳（None, 原因）。沒給的選填欄位是空字串。"""
    if not isinstance(entry, dict):
        return None, "不是物件"
    answer = {}
    for field in _ANSWER_FIELDS:
        value = entry.get(field) or ""
        if not isinstance(value, str):
            return None, f"{field} 不是字串"
        answer[field] = value
    for field in ("jp_term", "tw_term"):
        answer[field] = answer[field].strip()
        if not answer[field]:
            return None, f"缺 {field}"
    return answer, ""


def _record_unresolved(supabase, queue: dict[str, dict], still_open: dict[str, set]) -> int:
    """未解的詞：沒有列的建成 unresolved，已有的只更新 article_ids 與 updated_at。
    回傳新增的列數；單筆失敗印原因、繼續下一筆。"""
    added = 0
    table = "kb_review_queue"
    for term, ids in sorted(still_open.items()):
        row = {"article_ids": sorted(ids), "updated_at": _now()}
        try:
            if term in queue:
                if queue[term]["origin"] == _MIGRATED:
                    # 遷移列的 article_ids 是含舊譯名的文章（FR-014），標記出現的文章不蓋掉它
                    del row["article_ids"]
                supabase.table(table).update(row).eq("jp_term", term).execute()
            else:
                row |= {"jp_term": term, "status": _UNRESOLVED, "origin": _AUTO_KB}
                supabase.table(table).upsert(row, on_conflict="jp_term", ignore_duplicates=True).execute()
                added += 1
        except Exception as exc:
            logger.warning("無法把未解的詞 %s 寫進佇列（%s）：%s", term, "更新" if term in queue else "新增", exc)
    return added


def _remove_from_queue(supabase, terms: list[str], why: str, **only) -> int:
    """逐筆刪掉佇列的列，回傳實際刪掉幾筆；only 是刪除時還要符合的欄位值，讀佇列之後被改掉的列不刪。
    沒刪到與失敗各印一句（帶 why：為什麼要移除）、繼續下一筆。"""
    removed = 0
    for term in terms:
        try:
            query = supabase.table("kb_review_queue").delete().eq("jp_term", term)
            for column, value in only.items():
                query = query.eq(column, value)
            if query.execute().data:
                removed += 1
            else:
                logger.info("沒有從佇列移除 %s（%s）：沒有符合的列，讀佇列之後被改過或已不在", term, why)
        except Exception as exc:
            logger.warning("無法從佇列移除 %s（%s）：%s", term, why, exc)
    return removed


def _report_base_term_consistency(suggested: list[dict], known_jp: dict[str, str]) -> None:
    """這次的建議裡原文含詞根的，分三種印進 log（個數是新詞數），已確認的例外另印個數；沒沿用又沒理由的，加一行
    Actions annotation。只報告，不擋建議進佇列。"""
    checked = term_consistency.check_new_terms(suggested, known_jp)
    if not checked:
        return
    by_state = {s: [c for c in checked if c.state == s] for s in (
        term_consistency.FOLLOWED, term_consistency.EXPLAINED, term_consistency.UNEXPLAINED)}
    unexplained = by_state[term_consistency.UNEXPLAINED]
    logger.info("========== 詞根一致性 ==========")
    logger.info("  沿用詞根：%d 個", len(by_state[term_consistency.FOLLOWED]))
    logger.info("  沒沿用、有理由：%d 個", len(by_state[term_consistency.EXPLAINED]))
    for c in by_state[term_consistency.EXPLAINED]:
        for base, base_tw in c.missed:
            logger.info("    • %s → %s：詞根 %s 譯為 %s；理由：%s", c.jp, c.tw, base, base_tw, c.reason)
    logger.info("  沒沿用、沒理由：%d 個", len(unexplained))
    for c in unexplained:
        for base, base_tw in c.missed:
            logger.info("    • %s → %s：詞根 %s 譯為 %s", c.jp, c.tw, base, base_tw)
    logger.info("  已確認的例外：%d 個", sum(c.state == term_consistency.EXCEPTED for c in checked))
    logger.info("================================")
    if unexplained:
        print(f"::warning::術語收錄：{len(unexplained)} 個新詞的譯名沒沿用詞根譯法，清單在「詞根一致性」那段 log", flush=True)


def _analysis_output_rows() -> list[dict]:
    """不發布的第二級：這次 FFXIV 分析輸出裡帶標記的那幾篇，取代資料庫裡的 articles。
    路徑沒設、找不到、讀不了都各印一行，回空清單。"""
    head = "[不發布] 術語收錄的輸入："
    out_dir = os.environ.get("ANALYSIS_OUTPUT_DIR", "").strip()
    if not out_dir:
        logger.info("%s沒有這次的 FFXIV 分析輸出（未設 ANALYSIS_OUTPUT_DIR）", head)
        return []
    path = os.path.join(out_dir, _FFXIV_OUTPUT_FILE)
    try:
        articles = artifacts.read_articles(path)
    except FileNotFoundError:
        logger.info("%s沒有這次的 FFXIV 分析輸出（找不到 %s）", head, path)
        return []
    except (OSError, ValueError) as e:
        logger.warning("%s沒有這次的 FFXIV 分析輸出（讀不了 %s：%s）", head, path, e)
        return []
    rows = [r for r in articles if "[[" in json.dumps(r.get("analysis") or {}, ensure_ascii=False)]
    logger.info("%s%s 的 %d 篇，其中 %d 篇帶標記", head, path, len(articles), len(rows))
    return rows


def _report_would_write(mode: str, entries: list[dict], unknown_terms: list[str]) -> None:
    """不發布的第二級：Step 4 會存成待確認建議的項目，逐條印出並寫進 ANALYSIS_OUTPUT_DIR。"""
    logger.info("[不發布] 術語收錄：會寫入 %d 條，沒有寫入", len(entries))
    for e in entries:
        logger.info("  • %s → %s｜en_term：%s｜category：%s｜notes：%s",
                    e["jp_term"], e["tw_term"], e["en_term"], e["category"], e["notes"])

    def build():
        data = {"run_mode": mode, "unknown_terms": unknown_terms, "entry_count": len(entries), "entries": entries}
        return data, f"{len(entries)} 條"

    artifacts.write_json(logger, "術語收錄會寫入的條目", "ANALYSIS_OUTPUT_DIR", build, _ENTRIES_FILE)


if __name__ == "__main__":
    main()
