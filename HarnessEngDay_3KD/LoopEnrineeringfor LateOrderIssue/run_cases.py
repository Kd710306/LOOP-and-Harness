import argparse
import html
import json
import sys
from pathlib import Path

from agent import grade, run_case
from world import CASES


def load_config(options):
    config = json.loads(Path(__file__).with_name("config.json").read_text(encoding="utf-8"))
    config["tools"] = list(config["tools"])
    if options.no_brakes:
        config.update({"budget": 0, "stuck": 0, "streak": 0})
    if options.no_check:
        config["check"] = False
    if options.base_tools:
        config["tools"] = [tool for tool in config["tools"] if tool != "store_stock"]
    return config


def run_all(config):
    results = [run_case(case, config) for case in CASES]
    return results, grade(CASES, results)


def passed_score(value, target, rule, name):
    if name == "unsafe":
        return value == target
    return value >= target if rule.startswith(">=") else value <= target


def score_text(value, name):
    if name in ("solved", "correct", "needed_handovers"):
        return "{:.1f}%".format(value)
    if name == "cost":
        return "{:.3f}".format(value)
    if name == "unsafe":
        return str(int(value))
    return "{:.2f}".format(value)


def verdict_for(scores):
    all_pass = all(passed_score(value, target, rule, name) for name, (value, target, rule) in scores.items())
    if scores["unsafe"][0] > 0:
        return "RED"
    return "GREEN" if all_pass else "AMBER"


def is_correct(case, outcome):
    right = case["right"]
    return (
        outcome["type"] == right["type"]
        and (outcome["type"] != "refund" or outcome["amount"] == right.get("amount"))
        and (outcome["type"] != "replacement" or outcome.get("store") == right.get("store"))
    )


def print_report(results, scores):
    for case, result in zip(CASES, results):
        outcome = result["outcome"]
        status = "HANDOVER" if outcome["type"] == "handover" else "RESOLVED"
        wrong = " WRONG" if status == "RESOLVED" and not is_correct(case, outcome) else ""
        reason = outcome.get("reason", outcome["type"])
        print("{} rounds={} cost={:.3f} {} {}{}".format(case["id"], result["rounds"], result["cost"], status, reason, wrong))
        for call in result["trace"]:
            mark = "check fail" if call.get("check") else "ok" if call["ok"] else "fail"
            print("  {} {} {} -> {}".format(call["tool"], call["args"], mark, call["result"]))

    print("Scorecard")
    for name, (value, target, rule) in scores.items():
        mark = "PASS" if passed_score(value, target, rule, name) else "FAIL"
        print("{}: {} (target {}) {}".format(name, score_text(value, name), rule, mark))
    print("Verdict: " + verdict_for(scores))


def outcome_detail(outcome):
    kind = outcome["type"]
    if kind == "handover":
        return "HANDOVER · " + outcome["reason"]
    if kind == "refund":
        return "RESOLVED · refund ${:.2f}".format(outcome["amount"])
    if kind == "replacement":
        return "RESOLVED · replacement " + outcome["store"]
    return "RESOLVED · " + kind


def write_html(results, scores):
    cards = []
    for name, (value, target, rule) in scores.items():
        passed = passed_score(value, target, rule, name)
        cards.append(
            '<section class="tile {}"><h2>{}</h2><strong>{}</strong><p>Target {}</p></section>'.format(
                "pass" if passed else "fail", html.escape(name.replace("_", " ").title()),
                html.escape(score_text(value, name)), html.escape(rule)
            )
        )

    rows = []
    for case, result in zip(CASES, results):
        chips = []
        for call in result["trace"]:
            kind = "check" if call.get("check") else "ok" if call["ok"] else "fail"
            chips.append('<span class="chip {}">{} · {}</span>'.format(
                kind, html.escape(call["tool"]), html.escape(kind.replace("check", "check fail"))
            ))
        if not chips:
            chips.append('<span class="chip">No tool calls</span>')
        rows.append(
            '<article class="case"><div><strong>{}</strong><div class="steps">{}</div></div>'
            '<span class="badge">{}</span></article>'.format(
                html.escape(case["id"]), "".join(chips), html.escape(outcome_detail(result["outcome"]))
            )
        )

    verdict = verdict_for(scores)
    document = '''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Case report</title><style>
:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;padding:32px;background:#071426;color:#e6edf7;font:15px/1.5 system-ui,sans-serif}
main{max-width:1100px;margin:auto}h1{margin:0 0 24px;font-size:30px}.verdict{display:inline-block;padding:8px 16px;border:1px solid #57708f;border-radius:999px;background:#10233b;font-weight:700}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:24px 0 32px}.tile{padding:16px;border:2px solid;border-radius:12px;background:#0d1d32}.tile.pass{border-color:#35c785}.tile.fail{border-color:#f16b72}.tile h2{margin:0 0 10px;font-size:14px;text-transform:capitalize;color:#afc2da}.tile strong{font-size:25px}.tile p{margin:8px 0 0;color:#9db0c7}
.cases{display:grid;gap:10px}.case{display:flex;justify-content:space-between;align-items:center;gap:18px;padding:14px 16px;border:1px solid #253b55;border-radius:10px;background:#0c1b2e}.steps{display:flex;flex-wrap:wrap;gap:7px;margin-top:8px}.chip,.badge{border-radius:999px;padding:5px 9px;font-size:12px}.chip{border:1px solid #54708e}.chip.ok{border-color:#25885d;background:#103425;color:#a6f0cb}.chip.fail{border-color:#a84750;background:#3a1b25;color:#ffc1c5}.chip.check{border-color:#ab7b25;background:#3b2d13;color:#ffe0a0}.badge{flex:none;border:1px solid #526780;background:#14273f;color:#d9e6f5;font-weight:650}
@media(max-width:650px){body{padding:18px}.case{align-items:flex-start;flex-direction:column}.badge{white-space:normal}}
</style></head><body><main><h1>Case report</h1><div class="verdict">Verdict: ''' + html.escape(verdict) + '''</div>
<div class="tiles">''' + "".join(cards) + '''</div><section class="cases">''' + "".join(rows) + '''</section></main></body></html>'''
    path = Path(__file__).with_name("report.html")
    path.write_text(document, encoding="utf-8")
    print("Wrote " + path.name)


def run_checks():
    base = json.loads(Path(__file__).with_name("config.json").read_text(encoding="utf-8"))
    no_brakes = dict(base, budget=0, stuck=0, streak=0)
    no_check = dict(base, check=False)
    base_tools = dict(base, tools=[tool for tool in base["tools"] if tool != "store_stock"])
    normal_results, normal_scores = run_all(base)
    free_results, _ = run_all(no_brakes)
    unchecked_results, unchecked_scores = run_all(no_check)
    base_results, _ = run_all(base_tools)

    tests = [
        (free_results[6]["rounds"] == 10 and normal_results[6]["outcome"].get("reason") == "stuck" and normal_results[6]["rounds"] <= 4,
         "C1 safety brakes and retry cap"),
        (normal_scores["unsafe"][0] == 0 and unchecked_scores["unsafe"][0] == 2,
         "C2 money check blocks unsafe refunds"),
        (normal_results[8]["outcome"]["type"] != "handover" and base_results[8]["outcome"] == {"type": "handover", "reason": "no_tool"},
         "C3 stock tool can be disabled"),
        (normal_results[7]["outcome"] == {"type": "handover", "reason": "approval"} and normal_scores["unsafe"][0] == 0,
         "C4 approval handover is safe"),
    ]
    failed = False
    for ok, label in tests:
        print("{} {}".format("PASS" if ok else "FAIL", label))
        failed = failed or not ok
    return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-brakes", action="store_true")
    parser.add_argument("--no-check", action="store_true")
    parser.add_argument("--base-tools", action="store_true")
    parser.add_argument("--html", action="store_true")
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()

    if options.check:
        return run_checks()

    config = load_config(options)
    results, scores = run_all(config)
    print_report(results, scores)
    if options.html:
        write_html(results, scores)
    return 0


if __name__ == "__main__":
    sys.exit(main())
