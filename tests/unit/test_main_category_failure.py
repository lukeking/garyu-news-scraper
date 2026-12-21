"""類別處理失敗時 main() exit 1：其他類別照跑完，最後印一行點名失敗的類別再 exit 1（以前只記 log、照樣 exit 0）。
跑真的 main()，邊界沿用 test_main_dry_run 的 h；寫入失敗用會丟例外的 client 替身，收集失敗用會丟例外的收集替身。"""
import pytest

from tests.unit import test_main_dry_run as dry
from tests.unit.test_main_dry_run import h, main_mod  # noqa: F401（h 是 fixture）

# 2026-12-21 交通週報 buffer 寫入的錯誤（PostgREST 回的 APIError 字串就是這個 dict）
VECTOR_ERROR = {"message": 'type "public.vector" does not exist', "code": "42704", "hint": None, "details": None}
NO_ARTICLES = "所有 category 均無文章，結束執行"


def _failed_line(names):
    return f"[類別] {names} 處理失敗，這次執行以失敗結束"


class _TrafficWriteFails(dry._Query):
    """交通的列寫進 articles 時丟出寫入錯誤；其他寫入照 _Query 記下來。"""

    def execute(self):
        for name, args, _kwargs in self._ops:
            if self._table == "articles" and name == "upsert" and any(r.get("content_type") == "traffic" for r in args[0]):
                raise Exception(VECTOR_ERROR)
        return super().execute()


class _Client(dry._Client):
    def table(self, name):
        return _TrafficWriteFails(self, name)


@pytest.fixture
def traffic_write_fails(monkeypatch):
    monkeypatch.setattr(dry, "_Client", _Client)


def _run(h, mode=None):
    with pytest.raises(SystemExit) as exc:
        h.run(mode)
    return exc.value.code


def _collect_fails():
    raise RuntimeError("來源設定壞了")


def test_traffic_write_failure_still_runs_ffxiv_then_exits_1(h, traffic_write_fails):
    assert _run(h) == 1
    ((table, name, args, _kwargs),) = h.client.writes
    assert (table, name) == ("articles", "upsert")
    assert {r["content_type"] for r in args[0]} == {"ffxiv"}, "交通寫入失敗之後 FFXIV 照寫"
    assert f"[traffic] 處理失敗：{VECTOR_ERROR}" in h.msgs
    assert h.msgs[-2:] == ["========== 執行完成，共 2 篇 ==========", _failed_line("traffic")]


def test_only_traffic_selected_and_its_write_fails_exits_1_without_the_no_articles_line(h, traffic_write_fails, monkeypatch):
    monkeypatch.setenv("GARYU_CATEGORY", "traffic")
    assert _run(h) == 1
    assert h.client.writes == []
    assert NO_ARTICLES not in h.msgs, "寫入失敗不是沒有文章"
    assert h.msgs[-1] == _failed_line("traffic")


def test_every_category_failing_names_them_all_in_run_order(h):
    h.traffic_raw = h.ffxiv_raw = _collect_fails
    assert _run(h) == 1
    assert "[traffic] 處理失敗：來源設定壞了" in h.msgs
    assert "[ffxiv] 處理失敗：來源設定壞了" in h.msgs
    assert NO_ARTICLES not in h.msgs
    assert h.msgs[-1] == _failed_line("traffic、ffxiv")


@pytest.mark.parametrize("mode", ["dry-input", "dry-full"])
def test_dry_run_failure_exits_1_and_the_closing_line_stays_last(h, mode):
    h.traffic_raw = _collect_fails
    assert _run(h, mode) == 1
    assert h.msgs[-2] == _failed_line("traffic")
    assert h.msgs[-1].startswith("[不發布] 生成式 LLM 呼叫 "), "結尾那一行照樣在最後"


def test_no_failure_prints_no_failure_line_and_does_not_exit(h):
    msgs = h.run(None)
    assert not [m for m in msgs if m.startswith("[類別]") and "處理失敗" in m]
    assert msgs[-1] == "========== 執行完成，共 4 篇 ==========", "兩類各 2 篇"
