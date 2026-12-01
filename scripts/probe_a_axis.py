#!/usr/bin/env python3
"""A 軸探針（spec 021）：走真的重播 main(--regenerate)，只換讀進來的文章與送出的指令，記下每次呼叫的模型。
會呼叫 Gemini、照 prod key 計費；主題不是三軸、模型不符、內文缺篇、消融沒打到目標都拒跑（exit 2），不呼叫 Gemini。
介面：specs/021-accident-site-evidence/contracts/probe-a-axis-cli.md。"""
import argparse
import functools
import importlib.util
import inspect
import json
import os
import sys
import time

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _REPO_ROOT)

REPLAY = os.path.join(_REPO_ROOT, "scripts", "replay_report_review.py")
# research R1 第 4 處：system prompt 的「結構性懷疑論」那一句
SKEPTICISM = "本分析採「結構性懷疑論」方法：對官方新聞稿的歸因假設持系統性質疑，"
ABLATIONS = {"none": [], "drop-skepticism": [("HOT_TOPIC_SYSTEM_PROMPT", SKEPTICISM)]}
INSTRUCTION = ("HOT_TOPIC_SYSTEM_PROMPT", "HOT_TOPIC_PROMPT_TEMPLATE")


class Refused(BaseException):
    """拒跑。不繼承 Exception：重播的 regenerate() 會把 Exception 包成 ReplayError、exit 1。"""


def load_json(path):
    if path is None:
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_replay():
    spec = importlib.util.spec_from_file_location("replay_report_review", REPLAY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def topic_of(replay_argv: list):
    """`--` 之後的 --topic（照 argparse 的寫法，含 --topic=…）；沒帶回 None，留給重播自己的 argparse 報錯。"""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--topic")
    return parser.parse_known_args(replay_argv)[0].topic


def run_dir(out: str, group: str) -> str:
    n = 1
    while os.path.exists(os.path.join(out, f"{group}-run{n}")):
        n += 1
    return os.path.join(out, f"{group}-run{n}")


def ablate(analyzer, name: str) -> list:
    cuts = ABLATIONS[name]
    before = sum(len(getattr(analyzer, attr)) for attr in INSTRUCTION)
    for attr, cut in cuts:
        text = getattr(analyzer, attr)
        n = text.count(cut)
        if n != 1:
            raise Refused(f"消融 {name}：要刪的字串在 {attr} 出現 {n} 次（要剛好 1 次），指令可能改過，不跑")
        setattr(analyzer, attr, text.replace(cut, ""))
    after = sum(len(getattr(analyzer, attr)) for attr in INSTRUCTION)
    print(f"消融 {name}：刪 {len(cuts)} 段，指令範本 {before} → {after} 字")
    return [cut for _, cut in cuts]


def swap_articles(mod, bodies, prefix: dict):
    real_fetch = mod.fetch_articles

    def fetch(client, links):
        articles = real_fetch(client, links)
        if bodies is not None:
            missing = [a["link"] for a in articles if not bodies.get(a["link"])]
            if missing:
                raise Refused(f"內文替換：{len(missing)} 篇沒有內文，不拿殘缺的輸入重生成：" + "、".join(missing))
            for a in articles:
                a["summary"] = bodies[a["link"]]
        prefixed = [a for a in articles if a["link"] in prefix]
        for a in prefixed:
            a["summary"] = prefix[a["link"]] + (a.get("summary") or "")
        if bodies is None:
            print(f"內文替換：沒有（用存下來的摘要），其中 {len(prefixed)} 篇前面接了紀錄")
        else:
            sizes = [len(bodies[a["link"]]) for a in articles]
            print(f"內文替換：{len(articles)} 篇的 summary 換成內文（{min(sizes)}–{max(sizes)} 字），其中 {len(prefixed)} 篇前面接了紀錄")
        return articles

    mod.fetch_articles = fetch


def record_calls(analyzer, out_dir: str, name: str, cuts: list):
    real_call, calls = analyzer._call_gemini, []
    signature = inspect.signature(real_call)

    @functools.wraps(real_call)
    def call(*args, **kwargs):
        sent = signature.bind(*args, **kwargs)
        sent.apply_defaults()
        prompt, system = sent.arguments["prompt"], sent.arguments["system_prompt"]
        system = analyzer.SYSTEM_PROMPT if system is None else system
        left = [cut for cut in cuts if cut in prompt or cut in system]
        if left:
            raise Refused(f"消融 {name}：送出的指令仍含要刪的字串，探針沒打到目標：{left[0]}")
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "prompt.txt"), "w", encoding="utf-8") as f:
            f.write(f"## system prompt\n\n{system}\n\n## 指令\n\n{prompt}\n")
        started = time.monotonic()
        try:
            return real_call(*args, **kwargs)
        finally:
            calls.append({"model": sent.arguments["model"] or analyzer.GEMINI_MODEL,
                          "max_output_tokens": sent.arguments["max_output_tokens"], "timeout": sent.arguments["timeout"],
                          "seconds": round(time.monotonic() - started, 1)})
            with open(os.path.join(out_dir, "calls.json"), "w", encoding="utf-8") as f:
                json.dump(calls, f, ensure_ascii=False, indent=2)

    analyzer._call_gemini = call


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    cut = argv.index("--") if "--" in argv else len(argv)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--expect-model", required=True, help="三軸那條路徑該用的模型，例 gemini-4-neon；不同就拒跑")
    parser.add_argument("--group", required=True, help="組名：輸出在 <--out>/<組名>-run<N>/")
    parser.add_argument("--bodies", help="{link: 內文} 的 JSON：summary 換成內文，任一篇沒有就拒跑；沒給用存下來的摘要")
    parser.add_argument("--prefix", help="{link: 紀錄文字} 的 JSON：只接在列出的那幾篇的內文（或摘要）前面")
    parser.add_argument("--ablation", choices=list(ABLATIONS), default="none", help="要從指令刪掉的片段")
    parser.add_argument("--out", required=True, help="輸出的上層目錄")
    args = parser.parse_args(argv[:cut])
    replay_argv = argv[cut + 1:]
    bodies, prefix = load_json(args.bodies), load_json(args.prefix) or {}

    from dotenv import load_dotenv
    load_dotenv(os.path.join(_REPO_ROOT, ".env"))
    from src import analyzer

    try:
        mod = load_replay()
        topic = topic_of(replay_argv)
        if topic is not None and mod.template_of(topic) != "hot":
            raise Refused(f"主題不是三軸：「{topic}」重播判成 {mod.template_of(topic)} 模板，A 軸只在三軸報告裡，不跑")
        model = analyzer._model_from_env(mod.MODEL_ENV["hot"])
        if model != args.expect_model:
            raise Refused(f"模型不符：三軸那條路徑是 {model}，預期 {args.expect_model}，不跑")
        print(f"模型：{model}（三軸那條路徑；預期 {args.expect_model}）")
        cuts = ablate(analyzer, args.ablation)
        swap_articles(mod, bodies, prefix)
        out_dir = run_dir(args.out, args.group)
        record_calls(analyzer, out_dir, args.ablation, cuts)
        return mod.main([*replay_argv, "--regenerate", "--out", out_dir])
    except Refused as e:
        print(f"[探針] {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
