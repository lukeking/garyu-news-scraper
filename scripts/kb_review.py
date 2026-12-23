#!/usr/bin/env python3
"""術語庫的確認腳本（spec 024 FR-008、FR-014）：列出、確認、駁回 kb_review_queue 的建議；
migrate 把還沒人審過的自動列從 knowledge_base 搬進佇列，預設只列出，--apply 才搬。"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TW = timezone(timedelta(hours=8))

# 每個目標只讀自己的檔與變數；要求的主機見 _connection
TARGETS = {
    "prod": (".env", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "*.supabase.co"),
    "local": (".env.test.local", "SUPABASE_TEST_URL", "SUPABASE_TEST_SERVICE_ROLE_KEY", "127.0.0.1:54331"),
}
KB, QUEUE = "knowledge_base", "kb_review_queue"
# 值跟 scripts/auto_kb.py 相同（測試比對）；不 import 它：它一載入就讀 .env
SUGGESTED, REJECTED, MIGRATED = "suggested", "rejected", "migrated"
SUGGESTION_FIELDS = ("suggested_tw", "en_term", "category", "notes", "deviation_reason")
_QUEUE_COLUMNS = ", ".join(("jp_term", "status", "origin", "article_ids", *SUGGESTION_FIELDS))
_PAGE_ROWS = 1000


class _Refused(Exception):
    """還沒寫任何東西就拒絕（exit 2）。"""


class _Stop(Exception):
    """某一步失敗或讀回不符（exit 1）。"""

    def __init__(self, step: str, why):
        super().__init__(f"停在「{step}」：{why}")


def _say(text: str) -> None:
    print(f"[kb_review] {text}")


def _today() -> str:
    return datetime.now(_TW).date().isoformat()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connection(target: str) -> tuple[str, str, str]:
    """回傳（網址, 金鑰, 主機）。只看那個目標自己的檔，值照字面讀（不代入 ${名字}），不看行程的環境變數；缺變數或主機不符就拒絕。"""
    from dotenv import dotenv_values

    env_file, url_name, key_name, wanted = TARGETS[target]
    values = dotenv_values(os.path.join(_REPO, env_file), interpolate=False)
    found = {name: (values.get(name) or "").strip() for name in (url_name, key_name)}
    missing = "、".join(name for name, value in found.items() if not value)
    if missing:
        raise _Refused(f"{env_file} 缺 {missing}")
    place, matches = "（讀不懂的網址）", False
    try:
        parts = urlparse(found[url_name])
        place = parts.netloc.rpartition("@")[2]
        if target == "prod":
            matches = (parts.hostname or "").endswith(".supabase.co")
        else:
            matches = (parts.hostname, parts.port) == ("127.0.0.1", 54331)
    except ValueError:
        pass
    if not matches:
        raise _Refused(f"--target {target} 要求主機是 {wanted}，設定指向 {place}")
    return found[url_name], found[key_name], place


def _run(step: str, query) -> list[dict]:
    try:
        return query.execute().data or []
    except Exception as exc:
        raise _Stop(step, exc) from exc


def _select_all(step: str, build, order_col: str) -> list[dict]:
    """逐頁讀到空頁為止：PostgREST 單次回傳有上限（預設 1000 列），超過的列不報錯就讀不到。"""
    rows: list[dict] = []
    while True:
        page = _run(step, build().order(order_col).range(len(rows), len(rows) + _PAGE_ROWS - 1))
        if not page:
            return rows
        rows.extend(page)


def _row(sb, step: str, table: str, columns: str, jp: str) -> dict | None:
    rows = _run(step, sb.table(table).select(columns).eq("jp_term", jp))
    return rows[0] if rows else None


def _check_stored(sb, step: str, table: str, want: dict) -> None:
    got = _row(sb, step, table, ", ".join(want), want["jp_term"])
    if got != want:
        raise _Stop(step, f"跟寫入的不一樣（{got}）")


def _check_gone(sb, step: str, table: str, jp: str) -> None:
    if _row(sb, step, table, "jp_term", jp):
        raise _Stop(step, "那一列還在")


def _queue_row(sb, jp: str) -> dict:
    row = _row(sb, "讀佇列", QUEUE, _QUEUE_COLUMNS, jp)
    if row is None:
        raise _Refused(f"佇列沒有「{jp}」")
    return row


def _articles(ids) -> str:
    ids = ids or []
    return f"{len(ids)} 篇：{', '.join(map(str, ids)) or '（無）'}"


def _confirmed_notes(notes, note) -> str:
    """建議的 notes、確認日期、--note 各自成句：分析與詞根提示只取第一句，確認紀錄不能併進去。"""
    parts = [(p or "").strip() for p in (notes, f"{_today()} 確認", note)]
    return "".join(p if p.endswith("。") else p + "。" for p in parts if p)


def list_queue(sb) -> int:
    rows = _select_all("讀佇列", lambda: sb.table(QUEUE).select(_QUEUE_COLUMNS), "jp_term")
    if not rows:
        _say("佇列是空的")
        return 0
    for r in rows:
        suggestion = "沒有建議"
        if r["suggested_tw"]:
            suggestion = (f"建議：{r['suggested_tw']}（en_term：{r['en_term'] or '無'}、category：{r['category'] or '無'}、"
                          f"notes：{r['notes'] or '無'}、偏離理由：{r['deviation_reason'] or '無'}）")
        print(f"  • {r['jp_term']}｜{r['status']}｜{r['origin']}｜文章 {len(r['article_ids'] or [])} 篇｜{suggestion}")
    _say(f"佇列共 {len(rows)} 筆")
    return 0


def confirm(sb, jp: str, tw: str | None, note: str | None) -> int:
    row = _queue_row(sb, jp)
    existing = _row(sb, "讀 knowledge_base", KB, "tw_term", jp)
    if existing:
        raise _Refused(f"「{jp}」已經在 knowledge_base（譯名 {existing['tw_term']}），不覆寫")
    suggestion = (row["suggested_tw"] or "").strip() if row["status"] == SUGGESTED else ""
    final = suggestion if tw is None else tw.strip()
    if not final:
        raise _Refused(f"「{jp}」沒有譯名可寫（狀態 {row['status']}），用 --tw 給譯名")

    entry = {
        "jp_term": jp,
        "tw_term": final,
        "en_term": row["en_term"] or "",
        "category": row["category"] or "",
        "notes": _confirmed_notes(row["notes"], note),
        "auto_generated": False,
    }
    # 寫入之前先印：文章清單只在佇列那一列，後面不管停在哪一步都已經看得到
    if row["origin"] == MIGRATED and final != suggestion:
        old = f"「{suggestion}」" if suggestion else "（駁回時已清掉）"
        _say(f"譯名改過：文章裡的舊譯名{old}auto-kb 不會換，要另外處理；含舊譯名的文章 {_articles(row['article_ids'])}")
    # insert 不用 upsert：讀完之後才被寫進去的同一個詞，由唯一鍵擋下
    _run("寫 knowledge_base", sb.table(KB).insert(entry))
    _check_stored(sb, "讀回 knowledge_base", KB, entry)
    _say(f"已寫入 knowledge_base 並讀回：{jp} → {final}（notes：{entry['notes']}）")
    try:
        _run("刪佇列那一列", sb.table(QUEUE).delete().eq("jp_term", jp))
        _check_gone(sb, "讀回佇列", QUEUE, jp)
    except _Stop:
        _say("knowledge_base 已經寫入，沒有收回；佇列那一列還在的話，下一次 auto-kb 會當已收錄移除")
        raise
    _say(f"已從佇列移除並讀回：{jp}")
    _say("修補要再跑一次 auto-kb")
    return 0


def reject(sb, jp: str) -> int:
    row = _queue_row(sb, jp)
    cleared = {"status": REJECTED, **dict.fromkeys(SUGGESTION_FIELDS)}
    _run("寫佇列", sb.table(QUEUE).update({**cleared, "updated_at": _now()}).eq("jp_term", jp))
    _check_stored(sb, "讀回佇列", QUEUE, {"jp_term": jp, **cleared})
    _say(f"已駁回並讀回：{jp}（原本的建議：{row['suggested_tw'] or '無'}）")
    return 0


def _migrated_entry(row: dict, articles: list[tuple[int, str]]) -> dict:
    """knowledge_base 的一列搬進佇列的樣子；article_ids 是 analysis 文字含那個譯名的 FFXIV 文章。"""
    needle = json.dumps(row["tw_term"], ensure_ascii=False)[1:-1]
    blank = not row["tw_term"].strip()  # 空白的譯名是每一段文字的子字串，不拿來配文章
    return {
        "jp_term": row["jp_term"],
        "status": SUGGESTED,
        "origin": MIGRATED,
        "suggested_tw": row["tw_term"],
        "en_term": row["en_term"],
        "category": row["category"],
        "notes": row["notes"],
        "article_ids": [] if blank else [aid for aid, text in articles if needle in text],
    }


def _move(sb, entry: dict, resume: bool) -> None:
    jp = entry["jp_term"]
    table = sb.table(QUEUE)
    if resume:
        query = table.update({"article_ids": entry["article_ids"], "updated_at": _now()}).eq("jp_term", jp)
    else:
        query = table.insert(entry)
    _run(f"{jp}：寫佇列", query)
    _check_stored(sb, f"{jp}：讀回佇列", QUEUE, entry)
    # 帶 auto_generated：讀完之後才改成人工的列不刪，由讀回停下
    _run(f"{jp}：刪 knowledge_base 那一列", sb.table(KB).delete().eq("jp_term", jp).eq("auto_generated", True))
    _check_gone(sb, f"{jp}：讀回 knowledge_base", KB, jp)
    _say(f"已搬進佇列並讀回：{jp}")


def migrate(sb, since: datetime, apply: bool) -> int:
    rows = _select_all("讀 knowledge_base", lambda: (
        sb.table(KB).select("jp_term, tw_term, en_term, category, notes, created_at")
        .eq("auto_generated", True).gt("created_at", since.isoformat())), "jp_term")
    queued = {r["jp_term"]: r for r in _select_all(
        "讀佇列", lambda: sb.table(QUEUE).select(_QUEUE_COLUMNS), "jp_term")}
    articles = [(a["id"], json.dumps(a["analysis"] or {}, ensure_ascii=False)) for a in _select_all(
        "讀 articles", lambda: sb.table("articles").select("id, analysis").eq("content_type", "ffxiv"), "id")]

    todo, blocked = [], 0
    for r in rows:
        entry, old, state = _migrated_entry(r, articles), queued.get(r["jp_term"]), ""
        if old and any(old[k] != v for k, v in entry.items() if k != "article_ids"):
            blocked += 1
            state = f"｜不搬：佇列已有這個詞，內容不同（{old['status']}、{old['origin']}）"
        else:
            todo.append((entry, bool(old)))
            if old:
                state = "｜佇列已有同內容的遷移列，接著做完"
        print(f"  • {r['jp_term']} → {r['tw_term']}｜收錄 {r['created_at']}｜"
              f"含這個譯名的文章 {_articles(entry['article_ids'])}{state}")

    if apply:
        for done, (entry, resume) in enumerate(todo):
            try:
                _move(sb, entry, resume)
            except _Stop:
                _say(f"已搬完 {done} 列；停下的這一列之後還有 {len(todo) - done - 1} 列沒有動")
                raise
        _say(f"搬完 {len(todo)} 列、不搬 {blocked} 列")
    else:
        _say(f"乾跑：要搬 {len(todo)} 列、不搬 {blocked} 列，沒有寫入；加 --apply 才搬")
    if blocked:
        _say("不搬的詞：先跑一次 auto-kb（它會把已收錄的詞移出佇列），再重跑 migrate")
    return 1 if apply and blocked else 0


def _instant(text: str) -> datetime:
    try:
        at = datetime.fromisoformat(text)
    except ValueError:
        at = None
    if at is None or at.tzinfo is None:
        raise argparse.ArgumentTypeError(f"要帶時區的時間，例如 2026-12-20T12:00:00Z，收到 {text}")
    return at


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target", required=True, choices=TARGETS, help="prod 讀 .env，local 讀 .env.test.local；主機不符就拒跑")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="列出佇列的每一筆")
    p = sub.add_parser("confirm", help="寫進 knowledge_base，從佇列移除")
    p.add_argument("jp_term")
    p.add_argument("--tw", help="改用這個譯名；沒有建議的詞一定要給")
    p.add_argument("--note", help="加在 notes 最後的一句")
    p = sub.add_parser("reject", help="標成駁回，清掉建議")
    p.add_argument("jp_term")
    p = sub.add_parser("migrate", help="把 --since 之後自動收錄的列搬進佇列")
    p.add_argument("--since", required=True, type=_instant, help="帶時區的時間，只選晚於它的列")
    p.add_argument("--apply", action="store_true", help="真的搬；不帶只列出")
    args = ap.parse_args(argv)

    try:
        url, key, place = _connection(args.target)
        _say(f"目標：{args.target}（{place}）")
        from supabase import create_client
        sb = create_client(url, key)
        if args.command == "list":
            return list_queue(sb)
        if args.command == "confirm":
            return confirm(sb, args.jp_term, args.tw, args.note)
        if args.command == "reject":
            return reject(sb, args.jp_term)
        return migrate(sb, args.since, args.apply)
    except _Refused as exc:
        _say(f"拒絕：{exc}")
        return 2
    except _Stop as exc:
        _say(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
