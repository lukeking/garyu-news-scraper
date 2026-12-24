#!/usr/bin/env python3
"""術語庫的確認腳本（spec 024 FR-008、FR-014）：列出、確認、駁回 kb_review_queue 的建議；
確認時可以改譯名、英文名、類別與 notes。"""
import argparse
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


def _chosen(given: str | None, suggested: str | None) -> str:
    """沒帶旗標（None）照建議原樣；帶了就照寫，空字串是清掉那一欄。"""
    return (suggested or "") if given is None else given.strip()


def _confirmed_notes(notes, note) -> str:
    """notes、確認日期、--note 各自成句：分析與詞根提示只取第一句，確認紀錄不能併進去。"""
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


def confirm(sb, jp: str, tw: str | None, note: str | None, *, en: str | None, category: str | None,
            replace_notes: str | None) -> int:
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
        "en_term": _chosen(en, row["en_term"]),
        "category": _chosen(category, row["category"]),
        "notes": _confirmed_notes(_chosen(replace_notes, row["notes"]), note),
        "auto_generated": False,
    }
    # 寫入之前先印：文章清單只在佇列那一列，後面不管停在哪一步都已經看得到
    if row["origin"] == MIGRATED and final != suggestion:
        old = f"「{suggestion}」" if suggestion else "（駁回時已清掉）"
        _say(f"譯名改過：文章裡的舊譯名{old}auto-kb 不會換，要另外處理；含舊譯名的文章 {_articles(row['article_ids'])}")
    # insert 不用 upsert：讀完之後才被寫進去的同一個詞，由唯一鍵擋下
    _run("寫 knowledge_base", sb.table(KB).insert(entry))
    _check_stored(sb, "讀回 knowledge_base", KB, entry)
    _say(f"已寫入 knowledge_base 並讀回：{jp} → {final}（en_term：{entry['en_term'] or '無'}、"
         f"category：{entry['category'] or '無'}、notes：{entry['notes']}）")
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target", required=True, choices=TARGETS, help="prod 讀 .env，local 讀 .env.test.local；主機不符就拒跑")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="列出佇列的每一筆")
    p = sub.add_parser("confirm", help="寫進 knowledge_base，從佇列移除")
    p.add_argument("jp_term")
    p.add_argument("--tw", help="改用這個譯名；沒有建議的詞一定要給")
    p.add_argument("--en", help="改用這個英文名；空字串是清掉")
    p.add_argument("--category", help="改用這個類別；空字串是清掉")
    p.add_argument("--replace-notes", help="換掉建議的整段 notes，確認日期與 --note 照樣接在後面；空字串是清掉")
    p.add_argument("--note", help="加在 notes 最後的一句")
    p = sub.add_parser("reject", help="標成駁回，清掉建議")
    p.add_argument("jp_term")
    args = ap.parse_args(argv)

    try:
        url, key, place = _connection(args.target)
        _say(f"目標：{args.target}（{place}）")
        from supabase import create_client
        sb = create_client(url, key)
        if args.command == "list":
            return list_queue(sb)
        if args.command == "confirm":
            return confirm(sb, args.jp_term, args.tw, args.note, en=args.en, category=args.category,
                           replace_notes=args.replace_notes)
        if args.command == "reject":
            return reject(sb, args.jp_term)
        raise _Refused(f"子指令 {args.command} 沒有接上")
    except _Refused as exc:
        _say(f"拒絕：{exc}")
        return 2
    except _Stop as exc:
        _say(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
