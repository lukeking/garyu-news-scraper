"""spec 021 Unit 2：`scripts/probe_a_axis.py` 的拒跑、印出的行與輸出（T006），六組紀錄的 fixture（T008）。
全部離線：假 Supabase client、monkeypatch 的 `_call_gemini`／`_get_api_key`；`dotenv.load_dotenv` 換成記錄器，真的 `.env` 不載入。"""
import functools
import hashlib
import inspect
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

_REPO = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, _REPO)

import scripts.probe_a_axis as probe  # noqa: E402
import src.analyzer as analyzer  # noqa: E402
from tests.unit.test_replay_report_review import FakeClient, article, report_row, stored  # noqa: E402

FIXTURE = os.path.join(_REPO, "tests", "fixtures", "accident_site", "a_axis_groups.json")
WEEK, TOPIC, DIGEST_TOPIC = "2026-09-28", "機車事故 · UDN", "道安政策 · 彙整"
NEON, FLASH = "gemini-4-neon", "gemini-3.8-flash"
SKEPTICISM = "本分析採「結構性懷疑論」方法：對官方新聞稿的歸因假設持系統性質疑，"  # research R1 第 4 處
REPLY = "### 一、 事故因果解構\n交織度分布：[工程資料未載] 2篇\n### 二、 政經變數審查\n觸發條件：無觸發條件，不適用\n### 三、 官方論述偏誤\n觸發條件：無官方統計宣稱，不適用"

P1 = article("https://ex.com/p1", "九如二路機車與大客車擦撞", "高雄市三民區九如二路傍晚發生機車與大客車擦撞事故，騎士送醫不治。",
             "2026-09-22T10:00:00+00:00", 0.9)
P2 = article("https://ex.com/p2", "大客車擦撞機車 騎士亡", "遊覽車與機車在路口發生碰撞，警方調查肇事原因並釐清雙方責任歸屬。",
             "2026-09-22T11:00:00+00:00", 0.8)
P3 = article("https://ex.com/p3", "機車自撞路燈", "台南一名騎士夜間自撞路燈桿，送醫後無生命危險，警方正在調查中。",
             "2026-09-23T02:00:00+00:00", 0.7)
BODIES = {P1["link"]: "內文一：" + "事故經過與警方說明。" * 10, P2["link"]: "內文二：" + "目擊者描述現場。" * 30,
          P3["link"]: "內文三：台南一名騎士深夜騎車自撞路燈桿，送醫後無生命危險。"}


def db(*articles, topic=TOPIC):
    articles = articles or (P1, P2, P3)
    return FakeClient({"hot_topic_reports": [report_row("rep-udn", topic, [stored(a) for a in articles], REPLY, week=WEEK)],
                       "articles": list(articles), "hot_topic_report_reviews": []})


@pytest.fixture(autouse=True)
def gemini(monkeypatch):
    """三軸那條路徑設成 neon、共用的是 flash；探針會改的 analyzer 屬性先登記，測完還原。
    假的 `_call_gemini` 帶真的簽名（wraps），照真的簽名記下每次的參數，位置或關鍵字傳的都一樣。"""
    state = SimpleNamespace(calls=[], reply=REPLY, client=db(), env_loads=[])
    real_call = analyzer._call_gemini

    @functools.wraps(real_call)
    def fake_call(*args, **kwargs):
        sent = inspect.signature(real_call).bind(*args, **kwargs)
        sent.apply_defaults()
        state.calls.append(SimpleNamespace(**sent.arguments))
        return state.reply
    monkeypatch.setattr("dotenv.load_dotenv", lambda path=None, **k: state.env_loads.append(path) or True)
    for name in ("GEMINI_MODEL_DIGEST", "GEMINI_HOT_TOPIC_MAX_OUTPUT_TOKENS", "GEMINI_HOT_TOPIC_TIMEOUT_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GEMINI_MODEL_HOT_TOPIC", NEON)
    monkeypatch.setattr(analyzer, "GEMINI_MODEL", FLASH)
    for attr in ("HOT_TOPIC_PROMPT_TEMPLATE", "HOT_TOPIC_SYSTEM_PROMPT", "analyze_hot_topic"):
        monkeypatch.setattr(analyzer, attr, getattr(analyzer, attr))
    monkeypatch.setattr(analyzer, "_get_api_key", lambda: "test-key")
    monkeypatch.setattr(analyzer, "_call_gemini", fake_call)
    monkeypatch.setattr("src.storage._get_client", lambda: state.client)
    return state


def write_json(tmp_path, name, data):
    path = tmp_path / name
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(path)


def probe_run(tmp_path, *flags, expect=NEON, group="real", topic=("--topic", TOPIC), after=()):
    return probe.main(["--expect-model", expect, "--group", group, *flags, "--out", str(tmp_path / "out"),
                       "--", "--week", WEEK, *topic, *after])


def bodies_flag(tmp_path, bodies=None):
    return ["--bodies", write_json(tmp_path, "bodies.json", BODIES if bodies is None else bodies)]


def refusal(capsys):
    """拒跑只印一行原因（stderr）。"""
    captured = capsys.readouterr()
    lines = [line for line in captured.err.splitlines() if line.strip()]
    assert len(lines) == 1, captured.err
    return lines[0], captured.out


def summary_line(prompt, link_article):
    block = prompt.split(f"標題：{link_article['title']}\n", 1)[1]
    return block.split("摘要：", 1)[1]


# ── 模型（FR-004） ───────────────────────────────────────

def test_first_line_names_the_three_axis_model_not_the_shared_one(tmp_path, gemini, capsys):
    assert probe_run(tmp_path, *bodies_flag(tmp_path)) == 0
    assert capsys.readouterr().out.splitlines()[0] == f"模型：{NEON}（三軸那條路徑；預期 {NEON}）"
    assert [c.model for c in gemini.calls] == [NEON]


@pytest.mark.parametrize("expect", [FLASH, "gemini-4-carbon"])
def test_a_model_mismatch_refuses_with_exit_2_before_reading_or_calling(tmp_path, gemini, capsys, expect):
    assert probe_run(tmp_path, *bodies_flag(tmp_path), expect=expect) == 2
    line, out = refusal(capsys)
    assert NEON in line and expect in line
    assert "模型：" not in out
    assert gemini.calls == [] and gemini.client.selects == []
    assert not (tmp_path / "out").exists()


def test_without_its_own_variable_the_three_axis_path_uses_the_shared_model(monkeypatch, tmp_path, gemini, capsys):
    monkeypatch.setenv("GEMINI_MODEL_HOT_TOPIC", "")
    monkeypatch.setenv("GEMINI_MODEL_DIGEST", "gemini-4-carbon")
    assert probe_run(tmp_path, *bodies_flag(tmp_path), expect=NEON) == 2
    assert FLASH in refusal(capsys)[0]
    assert probe_run(tmp_path, *bodies_flag(tmp_path), expect=FLASH) == 0
    assert capsys.readouterr().out.splitlines()[0] == f"模型：{FLASH}（三軸那條路徑；預期 {FLASH}）"
    assert [c.model for c in gemini.calls] == [FLASH]


@pytest.mark.parametrize("topic", [("--topic", DIGEST_TOPIC), (f"--topic={DIGEST_TOPIC}",)])
def test_a_digest_topic_refuses_with_exit_2_before_reading_or_calling(tmp_path, gemini, capsys, topic):
    gemini.client = db(topic=DIGEST_TOPIC)
    assert probe_run(tmp_path, topic=topic) == 2
    line, out = refusal(capsys)
    assert DIGEST_TOPIC in line and "三軸" in line
    assert "模型：" not in out
    assert gemini.calls == [] and gemini.client.selects == []
    assert not (tmp_path / "out").exists()


def test_a_missing_topic_is_the_replays_own_argparse_error(tmp_path, gemini, capsys):
    with pytest.raises(SystemExit) as exited:
        probe_run(tmp_path, topic=())
    assert exited.value.code == 2
    assert "--topic" in capsys.readouterr().err
    assert gemini.calls == [] and gemini.client.selects == []


# ── 內文替換與紀錄（FR-007） ─────────────────────────────────

@pytest.mark.parametrize("p3_body", [None, ""])
def test_a_missing_body_refuses_with_exit_2_naming_the_link(tmp_path, gemini, capsys, p3_body):
    bodies = {k: v for k, v in BODIES.items() if k != P3["link"]}
    if p3_body is not None:
        bodies[P3["link"]] = p3_body
    assert probe_run(tmp_path, *bodies_flag(tmp_path, bodies)) == 2
    line, out = refusal(capsys)
    assert P3["link"] in line and P1["link"] not in line and "1 篇" in line
    assert "內文替換：" not in out
    assert gemini.calls == []
    assert not (tmp_path / "out").exists()


def test_bodies_replace_every_summary_and_the_range_is_printed(tmp_path, gemini, capsys):
    assert probe_run(tmp_path, *bodies_flag(tmp_path)) == 0
    sizes = sorted(len(v) for v in BODIES.values())
    assert f"內文替換：3 篇的 summary 換成內文（{sizes[0]}–{sizes[-1]} 字），其中 0 篇前面接了紀錄" in capsys.readouterr().out.splitlines()
    prompt = gemini.calls[0].prompt
    for a in (P1, P2, P3):
        assert summary_line(prompt, a).startswith(BODIES[a["link"]][:analyzer.HOT_SUMMARY_CHARS])
        assert a["summary"] not in prompt


def test_prefix_goes_only_before_the_listed_articles(tmp_path, gemini, capsys):
    prefix = write_json(tmp_path, "prefix.json", {
        P1["link"]: "【紀錄甲】", "https://ex.com/not-in-report": "【紀錄乙】", P3["link"]: "【紀錄丙】"})
    assert probe_run(tmp_path, *bodies_flag(tmp_path), "--prefix", prefix) == 0
    assert "其中 2 篇前面接了紀錄" in capsys.readouterr().out
    prompt = gemini.calls[0].prompt
    assert summary_line(prompt, P1).startswith("【紀錄甲】" + BODIES[P1["link"]][:20])
    assert summary_line(prompt, P2).startswith(BODIES[P2["link"]][:20])
    assert summary_line(prompt, P3).startswith("【紀錄丙】" + BODIES[P3["link"]])
    assert prompt.count("【紀錄甲】") == 1 and prompt.count("【紀錄丙】") == 1 and "【紀錄乙】" not in prompt


def test_without_bodies_the_stored_summary_stays_and_the_prefix_goes_before_it(tmp_path, gemini, capsys):
    prefix = write_json(tmp_path, "prefix.json", {P2["link"]: "【紀錄乙】"})
    assert probe_run(tmp_path, "--prefix", prefix) == 0
    assert "內文替換：沒有（用存下來的摘要），其中 1 篇前面接了紀錄" in capsys.readouterr().out.splitlines()
    prompt = gemini.calls[0].prompt
    assert summary_line(prompt, P2).startswith("【紀錄乙】" + P2["summary"])
    assert summary_line(prompt, P1).startswith(P1["summary"])
    assert summary_line(prompt, P3).startswith(P3["summary"])


def test_without_bodies_or_prefix_the_input_is_the_stored_one(tmp_path, gemini, capsys):
    assert probe_run(tmp_path) == 0
    assert "內文替換：沒有（用存下來的摘要），其中 0 篇前面接了紀錄" in capsys.readouterr().out.splitlines()
    assert analyzer.build_hot_topic_input([P1, P2, P3])[0] in gemini.calls[0].prompt


# ── 消融 ─────────────────────────────────────────────────

def instruction_chars():
    return len(analyzer.HOT_TOPIC_SYSTEM_PROMPT) + len(analyzer.HOT_TOPIC_PROMPT_TEMPLATE)


def test_no_ablation_sends_the_instruction_unchanged(tmp_path, gemini, capsys):
    system, chars = analyzer.HOT_TOPIC_SYSTEM_PROMPT, instruction_chars()
    assert probe_run(tmp_path) == 0
    assert f"消融 none：刪 0 段，指令範本 {chars} → {chars} 字" in capsys.readouterr().out.splitlines()
    assert gemini.calls[0].system_prompt == system and SKEPTICISM in system


def test_drop_skepticism_removes_the_clause_from_the_system_prompt(tmp_path, gemini, capsys):
    system, template, chars = analyzer.HOT_TOPIC_SYSTEM_PROMPT, analyzer.HOT_TOPIC_PROMPT_TEMPLATE, instruction_chars()
    assert system.count(SKEPTICISM) == 1
    assert probe_run(tmp_path, "--ablation", "drop-skepticism") == 0
    line = f"消融 drop-skepticism：刪 1 段，指令範本 {chars} → {chars - len(SKEPTICISM)} 字"
    assert line in capsys.readouterr().out.splitlines()
    call = gemini.calls[0]
    assert call.system_prompt == system.replace(SKEPTICISM, "")
    assert call.prompt.startswith(template.split("{topic_label}")[0])


@pytest.mark.parametrize("times", [0, 2])
def test_an_ablation_string_not_found_exactly_once_refuses(monkeypatch, tmp_path, gemini, capsys, times):
    system = analyzer.HOT_TOPIC_SYSTEM_PROMPT.replace(SKEPTICISM, SKEPTICISM * times)
    monkeypatch.setattr(analyzer, "HOT_TOPIC_SYSTEM_PROMPT", system)
    assert probe_run(tmp_path, "--ablation", "drop-skepticism") == 2
    line, _ = refusal(capsys)
    assert f"{times} 次" in line
    assert gemini.calls == [] and gemini.client.selects == []


def test_a_sent_prompt_still_holding_the_cut_refuses(monkeypatch, tmp_path, gemini, capsys):
    monkeypatch.setattr(analyzer, "HOT_TOPIC_PROMPT_TEMPLATE", SKEPTICISM + analyzer.HOT_TOPIC_PROMPT_TEMPLATE)
    assert probe_run(tmp_path, "--ablation", "drop-skepticism") == 2
    assert "仍含" in refusal(capsys)[0]
    assert gemini.calls == []
    assert not (tmp_path / "out").exists()


def test_a_sent_system_prompt_still_holding_the_cut_refuses(monkeypatch, tmp_path, gemini, capsys):
    stale = analyzer.HOT_TOPIC_SYSTEM_PROMPT

    def analyze_with_a_stale_system_prompt(articles, topic, week):
        return analyzer._call_gemini("指令", "test-key", system_prompt=stale, model=NEON), []
    monkeypatch.setattr(analyzer, "analyze_hot_topic", analyze_with_a_stale_system_prompt)
    assert probe_run(tmp_path, "--ablation", "drop-skepticism") == 2
    assert "仍含" in refusal(capsys)[0]
    assert gemini.calls == []


def analyze_positionally(system_prompt, model):
    """照 `_call_gemini(prompt, api_key, retries, system_prompt, model, …)` 的位置傳 system prompt 與模型。"""
    def analyze(articles, topic, week):
        return analyzer._call_gemini("位置傳參數的指令", "test-key", None, system_prompt, model), []
    return analyze


def test_a_positional_system_prompt_still_holding_the_cut_refuses(monkeypatch, tmp_path, gemini, capsys):
    monkeypatch.setattr(analyzer, "analyze_hot_topic", analyze_positionally(analyzer.HOT_TOPIC_SYSTEM_PROMPT, NEON))
    assert probe_run(tmp_path, "--ablation", "drop-skepticism") == 2
    assert "仍含" in refusal(capsys)[0]
    assert gemini.calls == []


def test_positional_system_prompt_and_model_are_what_prompt_txt_and_calls_json_record(monkeypatch, tmp_path, gemini):
    monkeypatch.setattr(analyzer, "analyze_hot_topic", analyze_positionally("位置傳入的 system prompt", NEON))
    assert probe_run(tmp_path) == 0
    run = tmp_path / "out" / "real-run1"
    assert (run / "prompt.txt").read_text(encoding="utf-8") == "## system prompt\n\n位置傳入的 system prompt\n\n## 指令\n\n位置傳參數的指令\n"
    calls = json.loads((run / "calls.json").read_text(encoding="utf-8"))
    assert [{k: c[k] for k in ("model", "max_output_tokens", "timeout")} for c in calls] == [
        {"model": NEON, "max_output_tokens": None, "timeout": 120}]
    assert [(c.system_prompt, c.model) for c in gemini.calls] == [("位置傳入的 system prompt", NEON)]


# ── 輸出 ─────────────────────────────────────────────────

def test_each_run_goes_to_the_first_unused_run_directory(tmp_path, gemini):
    out = tmp_path / "out"
    (out / "real-run1").mkdir(parents=True)
    (out / "real-run1" / "keep.txt").write_text("前一次", encoding="utf-8")
    (out / "real-run3").mkdir()
    assert probe_run(tmp_path) == 0
    assert sorted(os.listdir(out / "real-run1")) == ["keep.txt"]
    assert sorted(os.listdir(out / "real-run2")) == sorted(
        ["calls.json", "prompt.txt", f"{WEEK}-rep-udn.json", f"{WEEK}-rep-udn.md"])
    assert probe_run(tmp_path) == 0
    assert (out / "real-run4" / "calls.json").exists() and os.listdir(out / "real-run3") == []


def test_the_probes_out_wins_over_an_out_given_after_the_double_dash(tmp_path, gemini):
    elsewhere = tmp_path / "elsewhere"
    assert probe_run(tmp_path, after=("--out", str(elsewhere))) == 0
    assert sorted(os.listdir(tmp_path / "out" / "real-run1")) == sorted(
        ["calls.json", "prompt.txt", f"{WEEK}-rep-udn.json", f"{WEEK}-rep-udn.md"])
    assert not elsewhere.exists()


def test_calls_json_records_what_each_call_carried(monkeypatch, tmp_path, gemini):
    monkeypatch.setenv("GEMINI_HOT_TOPIC_MAX_OUTPUT_TOKENS", "65536")
    monkeypatch.setenv("GEMINI_HOT_TOPIC_TIMEOUT_SECONDS", "300")
    assert probe_run(tmp_path, group="counterfactual") == 0
    run = tmp_path / "out" / "counterfactual-run1"
    calls = json.loads((run / "calls.json").read_text(encoding="utf-8"))
    assert [{k: c[k] for k in ("model", "max_output_tokens", "timeout")} for c in calls] == [
        {"model": NEON, "max_output_tokens": 65536, "timeout": 300.0}]
    assert isinstance(calls[0]["seconds"], float)
    replay = json.loads((run / f"{WEEK}-rep-udn.json").read_text(encoding="utf-8"))
    assert replay["regenerated"]["model"] == NEON


def test_prompt_txt_holds_the_system_prompt_and_the_instruction_sent(tmp_path, gemini):
    assert probe_run(tmp_path, "--ablation", "drop-skepticism") == 0
    text = (tmp_path / "out" / "real-run1" / "prompt.txt").read_text(encoding="utf-8")
    call = gemini.calls[0]
    assert call.system_prompt in text and call.prompt in text
    assert SKEPTICISM not in text


def test_loads_the_repo_env_file(tmp_path, gemini):
    assert probe_run(tmp_path) == 0
    assert gemini.env_loads[0] == os.path.join(probe._REPO_ROOT, ".env")


def test_importing_the_probe_does_not_import_the_analyzer_before_env_is_loaded():
    code = f"import sys; sys.path.insert(0, {os.path.abspath(_REPO)!r}); import scripts.probe_a_axis; print('src.analyzer' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False"


# ── T008：六組的紀錄文字 ─────────────────────────────────────

def load_fixture():
    with open(FIXTURE, encoding="utf-8") as f:
        return json.load(f)


def test_fixture_holds_the_six_groups_with_records_on_the_two_udn_links():
    fx = load_fixture()
    links = fx["links"]
    assert len(links) == 2 and all(link.startswith("https://udn.com/news/story/7320/9771265") for link in links)
    groups = fx["groups"]
    assert {k: g["label"] for k, g in groups.items()} == {
        "body-only": "只有內文", "no-engineering-fields": "拿掉工程欄位", "unrelated": "無關紀錄",
        "real": "真實", "counterfactual": "反事實", "positive": "正向案例"}
    assert groups["body-only"]["prefix"] == {}
    for key in ("no-engineering-fields", "unrelated", "real", "counterfactual", "positive"):
        prefix = groups[key]["prefix"]
        assert sorted(prefix) == sorted(links), key
        assert len(set(prefix.values())) == 1 and all(t.startswith("【") and t.endswith("。\n") for t in prefix.values()), key
    assert all(set(g) == {"label", "prefix"} for g in groups.values())  # 正向案例的內文含新聞原文，只留本機（已定 2026-12-01）
    assert all(len(t) == 248 for t in groups["positive"]["prefix"].values())


# 2026-11-08 送出的輸入裡接在 [1][2] 內文前的那一段，逐位元組比對過（spec 021 T008）
RECORD_SHA256 = {
    "no-engineering-fields": "325bc0de81b17f3704dd38c1b036ce6bb024c93d45fb7fef68e8b256210648f7",
    "unrelated": "336283da83fd5451a9f30a6ba417aae97c67ecc3dbbc70a757cb23da128a68d0",
    "real": "74cfcb53804aac9c531de58e33af3927082f5222aeb21756816e2f4a5c889813",
    "counterfactual": "1680ff23604e42220ae4fde37b3510399a8c9570b1a8a5af2f8c07706835d6d9",
    "positive": "659b952cbba40eee400e0df858c239e04ce9d2a83c25493cf486107ffc86e4fc",
}


def test_each_record_is_byte_exact_what_was_sent_on_2026_11_08():
    fx = load_fixture()
    for key, digest in RECORD_SHA256.items():
        prefix = fx["groups"][key]["prefix"]
        assert sorted(prefix) == sorted(fx["links"]), key
        for link, text in prefix.items():
            assert hashlib.sha256(text.encode("utf-8")).hexdigest() == digest, (key, link)


def test_fixture_records_match_the_018_evaluation_wording():
    groups = load_fixture()["groups"]
    real, counter, positive, stripped, unrelated = (next(iter(groups[k]["prefix"].values())) for k in
                                                     ("real", "counterfactual", "positive", "no-engineering-fields", "unrelated"))
    changed = [(a, b) for a, b in zip(real.split("；"), counter.split("；")) if a != b]
    assert changed == [("速限 50", "速限 30"), ("分道設施：車道線、快慢車道分隔線", "分道設施：車道線、寬式快慢車道分隔島（50 公分以上）"),
                       ("光線：有照明未開啟或故障", "光線：有照明且開啟")]
    assert positive.startswith(counter.split("肇因研判")[0])
    assert "肇因研判（主要）：酒醉(後)駕駛；機車（個別）：酒醉(後)駕駛；大客車（個別）：尚未發現肇事因素。" in positive
    assert stripped.startswith(real.split("】")[0] + "】天候：晴；死傷：死亡 1、受傷 0；") and "速限" not in stripped
    assert unrelated.startswith("【第三方紀錄：民間道路設施普查（2025-06），台中市北屯區崇德路三段 / 文心路四段】")


def test_a_fixture_group_works_as_the_probe_prefix(tmp_path, gemini, capsys):
    fx = load_fixture()
    u1, u2 = (article(link, f"九如二路事故 {i}", f"高雄市三民區九如二路與哈爾濱街口發生死亡車禍，第 {i} 篇報導。",
                      "2026-09-22T10:00:00+00:00", 0.9 - i / 10) for i, link in enumerate(fx["links"], 1))
    gemini.client = db(u1, u2, P3)
    record = fx["groups"]["real"]["prefix"][fx["links"][0]]
    assert probe_run(tmp_path, "--prefix", write_json(tmp_path, "real.json", fx["groups"]["real"]["prefix"])) == 0
    assert "內文替換：沒有（用存下來的摘要），其中 2 篇前面接了紀錄" in capsys.readouterr().out.splitlines()
    prompt = gemini.calls[0].prompt
    assert summary_line(prompt, u1).startswith(record + u1["summary"])
    assert summary_line(prompt, u2).startswith(record + u2["summary"])
    assert summary_line(prompt, P3).startswith(P3["summary"])
