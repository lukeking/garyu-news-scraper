"""GNS-20261115-raw：重播腳本與交通分析腳本，對同一份報告交給 check_report() 的輸入相同。"""
import importlib.util
import logging
import os
import sys
from unittest.mock import patch

import dotenv
import pytest

_ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, _ROOT)

from src import analyzer, report_review  # noqa: E402
import scripts.replay_report_review as replay  # noqa: E402

_SPEC = importlib.util.spec_from_file_location(
    "weekly_check_inputs_under_test", os.path.join(_ROOT, "scripts", "traffic_weekly_analysis.py"))
weekly = importlib.util.module_from_spec(_SPEC)
# 模組層會 load_dotenv() 與 logging.basicConfig()：擋掉，同 test_weekly_analysis_dry_run.py
with patch.object(dotenv, "load_dotenv", lambda *a, **k: False), \
        patch.object(logging, "basicConfig", lambda *a, **k: None):
    _SPEC.loader.exec_module(weekly)

ARTICLES = [
    {"link": "https://n.example/a", "title": "甲路口事故", "summary": "甲路口事故",
     "published": "2026-11-10T09:00:00+08:00"},
    {"link": "https://n.example/b", "title": "乙路段改善", "summary": "長" * 700,
     "published": "2026-11-11T09:00:00+08:00"},
    {"link": "https://n.example/c", "title": "丙橋封閉", "summary": "丙" + "橋梁檢修工程說明" * 5,
     "published": "2026-11-12"},
]
REPORT_ORDER = ["https://n.example/c", "https://n.example/a", "https://n.example/b"]


@pytest.mark.parametrize("template", ["hot", "digest"])
def test_replay_and_weekly_hand_check_report_the_same_inputs(template, monkeypatch):
    seen = []

    def record(text, **kwargs):
        seen.append((text, kwargs))
        return {}

    monkeypatch.setattr(replay, "check_report", record)
    monkeypatch.setattr(report_review, "check_report", record)
    by_link = {a["link"]: a for a in ARTICLES}
    ordered = [by_link[link] for link in REPORT_ORDER]

    replay.run_checks("報告", template, ordered, replay.current_chars(template))
    weekly._check_hits({"report_text": "報告", "source_article_links": [{"link": link} for link in REPORT_ORDER]},
                       template, list(reversed(ARTICLES)))

    assert len(seen) == 2
    assert seen[0] == seen[1]
    kwargs = seen[0][1]
    assert [s["link"] for s in kwargs["sources"]] == REPORT_ORDER
    chars = analyzer.DIGEST_SUMMARY_CHARS if template == "digest" else analyzer.HOT_SUMMARY_CHARS
    assert len(kwargs["sources"][2]["summary"]) == chars
    assert kwargs["title_only_ids"] == [2]
