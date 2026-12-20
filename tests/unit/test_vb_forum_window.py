"""spec 015 T007：論壇回覆的固定週窗口——［該 ISO 週週一 00:00 UTC − 7 天, 該週一 00:00 UTC）。
spec 023 T001：排程那一天、起點下限、空窗口、設定先驗與窗口那一行（contracts/forum-window.md；M＝2027-01-04 週一）。"""
import importlib
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from types import SimpleNamespace
from unittest.mock import patch

import dotenv
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src import collector  # noqa: E402
from src.collector import _forum_window  # noqa: E402
from src.pipeline.ffxiv import FFXIVCategory  # noqa: E402

# 模組層會 load_dotenv() 與 logging.basicConfig()：照 test_main_dry_run.py 擋掉
with patch.object(dotenv, "load_dotenv", lambda *a, **k: False), \
        patch.object(logging, "basicConfig", lambda *a, **k: None):
    main_mod = importlib.import_module("src.main")

UTC = timezone.utc
THIS_WEEK = (datetime(2026, 10, 12, tzinfo=UTC), datetime(2026, 10, 19, tzinfo=UTC))
LAST_WEEK = (datetime(2026, 10, 5, tzinfo=UTC), datetime(2026, 10, 12, tzinfo=UTC))


@pytest.mark.parametrize("now", [
    datetime(2026, 10, 19, 0, 0, tzinfo=UTC),     # 排程時刻本身
    datetime(2026, 10, 19, 0, 30, tzinfo=UTC),    # 延遲 30 分開跑
    datetime(2026, 10, 19, 2, 30, tzinfo=UTC),    # 延遲 2.5 小時開跑
    datetime(2026, 10, 21, 10, 0, tzinfo=UTC),    # 同一週的週三重跑
])
def test_same_iso_week_gets_the_same_window(now):
    assert _forum_window(now) == THIS_WEEK


def test_sunday_night_gets_the_previous_window():
    assert _forum_window(datetime(2026, 10, 18, 23, 59, tzinfo=UTC)) == LAST_WEEK


def test_non_utc_now_is_judged_in_utc():
    # 日本時間週一 08:00 在 UTC 仍是週日 23:00
    jst_monday_morning = datetime(2026, 10, 19, 8, 0, tzinfo=timezone(timedelta(hours=9)))
    assert _forum_window(jst_monday_morning) == LAST_WEEK


def test_adjacent_weeks_meet_without_gap_or_overlap():
    first = _forum_window(datetime(2026, 10, 19, 1, 0, tzinfo=UTC))
    second = _forum_window(datetime(2026, 10, 26, 0, 45, tzinfo=UTC))
    assert first[1] == second[0]
    assert second[1] - second[0] == timedelta(days=7)


# ── spec 023：排程那一天、起點下限、窗口那一行（contracts/forum-window.md）──────

WEEKDAY_ENV = "FFXIV_FORUM_WINDOW_WEEKDAY"
START_ENV = "FFXIV_FORUM_WINDOW_START"


def _utc(*args):
    return datetime(*args, tzinfo=UTC)


M = _utc(2027, 1, 4)


def _set_env(monkeypatch, weekday, start):
    for name, value in ((WEEKDAY_ENV, weekday), (START_ENV, start)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)


ROW1_LINE = "論壇窗口：[2026-12-28T00:00:00+00:00, 2027-01-04T00:00:00+00:00)（以週一為界，起點下限 無）"
ROW2_LINE = "論壇窗口：[2027-01-04T00:00:00+00:00, 2027-01-08T00:00:00+00:00)（以週五為界，起點下限 2027-01-04）"
EMPTY_M_LINE = "論壇窗口是空的：起點下限 2027-01-04 不早於終點 2027-01-01T00:00:00+00:00，這次不收論壇"

# 契約「窗口」那張表的六列，順序照表
CONTRACT_ROWS = [
    pytest.param(_utc(2027, 1, 4, 13, 6), None, None, (_utc(2026, 12, 28), M), ROW1_LINE, id="mon-M-old-schedule"),
    pytest.param(_utc(2027, 1, 8, 9), "4", "2027-01-04", (M, _utc(2027, 1, 8)), ROW2_LINE, id="fri-M+4-new-schedule"),
    pytest.param(_utc(2027, 1, 15, 9), "4", "2027-01-04", (_utc(2027, 1, 8), _utc(2027, 1, 15)),
                 "論壇窗口：[2027-01-08T00:00:00+00:00, 2027-01-15T00:00:00+00:00)（以週五為界，起點下限 2027-01-04）",
                 id="fri-M+11-floor-not-binding"),
    pytest.param(_utc(2027, 1, 6, 10), "4", "2027-01-04", (M, _utc(2027, 1, 1)), EMPTY_M_LINE, id="wed-M+2-empty"),
    pytest.param(_utc(2027, 1, 7, 23, 59), "4", "2027-01-04", (M, _utc(2027, 1, 1)), EMPTY_M_LINE, id="thu-M+3-empty"),
    pytest.param(_utc(2027, 1, 8), "4", "2027-01-04", (M, _utc(2027, 1, 8)), ROW2_LINE, id="fri-M+4-at-0000"),
]

# 表外：週二到週日的名稱與終點、週一配上起作用的下限、下限剛好等於終點、空字串與前後空白
EXTRA_ROWS = [
    pytest.param(_utc(2027, 1, 7, 5), "2", None, (_utc(2026, 12, 30), _utc(2027, 1, 6)),
                 "論壇窗口：[2026-12-30T00:00:00+00:00, 2027-01-06T00:00:00+00:00)（以週三為界，起點下限 無）", id="wednesday"),
    pytest.param(_utc(2027, 1, 10), "6", None, (_utc(2027, 1, 3), _utc(2027, 1, 10)),
                 "論壇窗口：[2027-01-03T00:00:00+00:00, 2027-01-10T00:00:00+00:00)（以週日為界，起點下限 無）", id="sunday"),
    pytest.param(_utc(2027, 1, 10, 12), "1", None, (_utc(2026, 12, 29), _utc(2027, 1, 5)),
                 "論壇窗口：[2026-12-29T00:00:00+00:00, 2027-01-05T00:00:00+00:00)（以週二為界，起點下限 無）", id="tuesday"),
    pytest.param(_utc(2027, 1, 10, 12), "3", None, (_utc(2026, 12, 31), _utc(2027, 1, 7)),
                 "論壇窗口：[2026-12-31T00:00:00+00:00, 2027-01-07T00:00:00+00:00)（以週四為界，起點下限 無）", id="thursday"),
    pytest.param(_utc(2027, 1, 10, 12), "5", None, (_utc(2027, 1, 2), _utc(2027, 1, 9)),
                 "論壇窗口：[2027-01-02T00:00:00+00:00, 2027-01-09T00:00:00+00:00)（以週六為界，起點下限 無）", id="saturday"),
    pytest.param(_utc(2027, 1, 4, 13, 6), "0", "2026-12-30", (_utc(2026, 12, 30), M),
                 "論壇窗口：[2026-12-30T00:00:00+00:00, 2027-01-04T00:00:00+00:00)（以週一為界，起點下限 2026-12-30）",
                 id="monday-binding-floor"),
    pytest.param(_utc(2027, 1, 8, 9), "4", "2027-01-08", (_utc(2027, 1, 8), _utc(2027, 1, 8)),
                 "論壇窗口是空的：起點下限 2027-01-08 不早於終點 2027-01-08T00:00:00+00:00，這次不收論壇", id="floor-equals-end"),
    pytest.param(_utc(2027, 1, 4, 13, 6), "", "", (_utc(2026, 12, 28), M), ROW1_LINE, id="empty-strings"),
    pytest.param(_utc(2027, 1, 4, 13, 6), "  ", " ", (_utc(2026, 12, 28), M), ROW1_LINE, id="blank-values"),
    pytest.param(_utc(2027, 1, 8, 9), " 4 ", " 2027-01-04 ", (M, _utc(2027, 1, 8)), ROW2_LINE, id="surrounding-spaces"),
]


@pytest.mark.parametrize("now, weekday, start, window, line", CONTRACT_ROWS + EXTRA_ROWS)
def test_settings_decide_the_window_and_its_one_line(monkeypatch, caplog, now, weekday, start, window, line):
    _set_env(monkeypatch, weekday, start)
    with caplog.at_level(logging.INFO, logger="src.collector"):
        assert collector.forum_window_for_run(now) == window
    assert [r.getMessage() for r in caplog.records] == [line]


@pytest.mark.parametrize("now, weekday, floor, window", [
    (_utc(2027, 1, 4, 13, 6), 0, None, (_utc(2026, 12, 28), M)),
    (_utc(2027, 1, 8, 9), 4, M, (M, _utc(2027, 1, 8))),
    (_utc(2027, 1, 15, 9), 4, M, (_utc(2027, 1, 8), _utc(2027, 1, 15))),
    (_utc(2027, 1, 6, 10), 4, M, (M, _utc(2027, 1, 1))),
    (_utc(2027, 1, 7, 23, 59), 4, M, (M, _utc(2027, 1, 1))),
    (_utc(2027, 1, 8), 4, M, (M, _utc(2027, 1, 8))),
])
def test_window_function_takes_the_weekday_and_the_floor(now, weekday, floor, window):
    assert _forum_window(now, weekday, floor) == window


INVALID = [
    (WEEKDAY_ENV, "7"), (WEEKDAY_ENV, "-1"), (WEEKDAY_ENV, "x"), (WEEKDAY_ENV, "+4"), (WEEKDAY_ENV, "04"),
    (WEEKDAY_ENV, "４"), (WEEKDAY_ENV, " 7 "), (START_ENV, "2027-13-01"), (START_ENV, "x"), (START_ENV, "2027-02-30"),
    (START_ENV, "2027-1-4"), (START_ENV, "20270104"), (START_ENV, " x "),
]


@pytest.mark.parametrize("name, raw", INVALID)
def test_invalid_value_is_refused_with_its_name_and_value(monkeypatch, name, raw):
    _set_env(monkeypatch, None, None)
    monkeypatch.setenv(name, raw)
    with pytest.raises(ValueError) as e:
        collector.forum_window_settings()
    assert name in str(e.value) and repr(raw) in str(e.value)


def test_invalid_messages_say_what_is_accepted(monkeypatch):
    _set_env(monkeypatch, "7", None)
    with pytest.raises(ValueError) as e:
        collector.forum_window_settings()
    assert str(e.value) == "FFXIV_FORUM_WINDOW_WEEKDAY 的值不合法：'7'；要 0～6 的整數（0＝週一……6＝週日），沒設或空字串是 0"
    _set_env(monkeypatch, None, "2027-13-01")
    with pytest.raises(ValueError) as e:
        collector.forum_window_settings()
    assert str(e.value) == "FFXIV_FORUM_WINDOW_START 的值不合法：'2027-13-01'；要 YYYY-MM-DD 的日期，沒設或空字串是沒有下限"


# ── 一次收集一個窗口：FFXIVCategory().collect()，只換時鐘、RSS、串頁與 Lodestone ──

BASE = "https://forum.square-enix.com/ffxiv/threads"
BOARDS = [{"name": "論壇甲", "type": "vb_forum", "url": "https://rss/a"},
          {"name": "論壇乙", "type": "vb_forum", "url": "https://rss/b"}]
LODESTONE = {"name": "Lodestone", "type": "html_patch", "url": "https://lodestone/news"}
TIDS = (11, 12)


def _goto(tid):
    return f"{BASE}/{tid}-x?goto=newpost"


def _feed(tid):
    pub = format_datetime(_utc(2027, 1, 14, 12), usegmt=True)
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>t</title>'
            f"<item><title>串{tid}</title><link>{_goto(tid)}</link><pubDate>{pub}</pubDate>"
            f'<guid isPermaLink="true">{BASE}/{tid}-x</guid></item></channel></rss>').encode("utf-8")


def _thread_page(tid):
    # 日本時間 01-06、01-09、01-12 中午：以週一為界（M+11）收前兩則，以週五為界收後兩則
    posts = [(tid * 100 + day, f"01-{day:02d}-2027 12:00 PM", f"{tid}-{day}") for day in (6, 9, 12)]
    lis = "".join(f"<li id='post_{pid}'><span class='date'>{when}</span><div id='post_message_{pid}'>{text}</div></li>"
                  for pid, when, text in posts)
    return f"<html><body><ol id='posts'>{lis}</ol></body></html>"


def _wire(monkeypatch, now, weekday, start):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(collector, "datetime", Frozen)
    _set_env(monkeypatch, weekday, start)
    feeds = {b["url"]: _feed(tid) for b, tid in zip(BOARDS, TIDS)}
    pages = {_goto(tid): _thread_page(tid) for tid in TIDS}
    fetched = []
    monkeypatch.setattr(collector, "load_ffxiv_sources", lambda: [*BOARDS, LODESTONE])
    monkeypatch.setattr(collector, "_fetch_rss_bytes", lambda url: fetched.append(url) or feeds[url])
    monkeypatch.setattr(collector.requests, "get", lambda url, **kw: fetched.append(url) or SimpleNamespace(
        text=pages[url], raise_for_status=lambda: None))
    monkeypatch.setitem(collector.FETCHERS, "html_patch",
                        lambda s: fetched.append(s["name"]) or [{"title": "維護公告", "source": s["name"]}])
    monkeypatch.setattr(collector.time, "sleep", lambda s: None)
    return fetched


def _collect(caplog):
    with caplog.at_level(logging.INFO, logger="src.collector"):
        articles = FFXIVCategory().collect()
    return articles, [r.getMessage() for r in caplog.records]


def test_one_collection_logs_one_window_line_and_every_board_uses_that_window(monkeypatch, caplog):
    fetched = _wire(monkeypatch, _utc(2027, 1, 15, 9), "4", "2027-01-04")
    articles, msgs = _collect(caplog)
    line = "論壇窗口：[2027-01-08T00:00:00+00:00, 2027-01-15T00:00:00+00:00)（以週五為界，起點下限 2027-01-04）"
    assert [m for m in msgs if m.startswith("論壇窗口")] == [line]
    assert msgs[0] == line, "窗口那一行要在第一個論壇版之前"
    assert fetched == ["https://rss/a", _goto(11), "https://rss/b", _goto(12), "Lodestone"]
    assert [(a["source"], a.get("summary")) for a in articles] == [
        ("論壇甲", "[01/09 12:00] 11-9\n[01/12 12:00] 11-12"),
        ("論壇乙", "[01/09 12:00] 12-9\n[01/12 12:00] 12-12"),
        ("Lodestone", None),
    ]


@pytest.mark.parametrize("now, start, line", [
    (_utc(2027, 1, 6, 10), "2027-01-04", EMPTY_M_LINE),
    (_utc(2027, 1, 8, 9), "2027-01-08",
     "論壇窗口是空的：起點下限 2027-01-08 不早於終點 2027-01-08T00:00:00+00:00，這次不收論壇"),
], ids=["floor-after-end", "floor-equals-end"])
def test_empty_window_sends_no_board_request_and_still_collects_the_other_sources(monkeypatch, caplog, now, start, line):
    fetched = _wire(monkeypatch, now, "4", start)
    articles, msgs = _collect(caplog)
    assert [m for m in msgs if m.startswith("論壇窗口")] == [line]
    assert fetched == ["Lodestone"]
    assert [a["source"] for a in articles] == ["Lodestone"]
    assert "論壇甲: 0 筆" in msgs and "論壇乙: 0 筆" in msgs
    assert collector.last_collect_failures() == ([], 3)


def test_boards_use_the_handed_window_when_the_clock_crosses_the_scheduled_midnight(monkeypatch, caplog):
    # collect() 算窗口時是週四 23:59:59Z（空的），之後時鐘過了週五 00:00Z：各版照用收到的窗口，不自己重算
    fetched = _wire(monkeypatch, _utc(2027, 1, 7, 23, 59, 59), "4", "2027-01-04")
    first = iter([_utc(2027, 1, 7, 23, 59, 59)])

    class Advancing(datetime):
        @classmethod
        def now(cls, tz=None):
            return next(first, _utc(2027, 1, 8, 0, 0, 1))

    monkeypatch.setattr(collector, "datetime", Advancing)
    _articles, msgs = _collect(caplog)
    assert [m for m in msgs if m.startswith("論壇窗口")] == [EMPTY_M_LINE]
    assert fetched == ["Lodestone"]
    assert not [m for m in msgs if "沒有收到這次收集的論壇窗口" in m]


def test_board_without_a_handed_window_says_it_falls_back_to_the_default(monkeypatch, caplog):
    fetched = _wire(monkeypatch, _utc(2027, 1, 15, 9), "4", "2027-01-04")
    with caplog.at_level(logging.INFO, logger="src.collector"):
        articles = collector._fetch_vb_forum(dict(BOARDS[0]), now=_utc(2027, 1, 15, 9))
    msgs = [r.getMessage() for r in caplog.records]
    assert msgs[0] == "論壇甲: 沒有收到這次收集的論壇窗口，照預設（以週一為界、沒有下限）"
    assert fetched == ["https://rss/a", _goto(11)]
    assert [a["summary"] for a in articles] == ["[01/06 12:00] 11-6\n[01/09 12:00] 11-9"]


# ── 設定先驗：經真的 main()，只在選到 FFXIV 時驗，不合法就在收集之前結束 ──────

def _main_env(monkeypatch, category):
    monkeypatch.delenv("GARYU_RUN_MODE", raising=False)
    if category is None:
        monkeypatch.delenv("GARYU_CATEGORY", raising=False)
    else:
        monkeypatch.setenv("GARYU_CATEGORY", category)


@pytest.mark.parametrize("name, raw", [
    (WEEKDAY_ENV, "7"), (WEEKDAY_ENV, "-1"), (WEEKDAY_ENV, "x"), (START_ENV, "2027-13-01"), (START_ENV, "x"),
])
def test_invalid_setting_ends_the_ffxiv_run_before_any_source_is_touched(monkeypatch, name, raw):
    fetched = _wire(monkeypatch, _utc(2027, 1, 15, 9), None, None)
    monkeypatch.setenv(name, raw)
    loaded = []
    monkeypatch.setattr(collector, "load_ffxiv_sources", lambda: loaded.append(1) or [*BOARDS, LODESTONE])
    # 先驗被拿掉時 run 會走進逐類別的 try：讓它在過濾後停下，不碰資料庫與 LLM
    monkeypatch.setattr(FFXIVCategory, "filter", lambda self, raw: [])
    _main_env(monkeypatch, "ffxiv")
    with pytest.raises(ValueError) as e:
        main_mod.main()
    assert name in str(e.value) and repr(raw) in str(e.value)
    assert (loaded, fetched) == ([], [])


@pytest.mark.parametrize("category", ["ffxiv", "", None])
def test_settings_are_checked_before_the_run_whenever_ffxiv_is_selected(monkeypatch, category):
    _set_env(monkeypatch, "7", None)
    ran = []
    monkeypatch.setattr(main_mod, "_run", lambda *a: ran.append(a))
    _main_env(monkeypatch, category)
    with pytest.raises(ValueError, match=WEEKDAY_ENV):
        main_mod.main()
    assert ran == []


def test_traffic_only_run_does_not_read_the_forum_settings(monkeypatch):
    _set_env(monkeypatch, "7", "x")
    ran = []
    monkeypatch.setattr(main_mod, "_run", lambda *a: ran.append(a))
    _main_env(monkeypatch, "traffic")
    main_mod.main()
    assert [[c.name for c in selected] for _mode, selected, _skipped in ran] == [["traffic"]]
