"""Verify lab behavior.

Run all five checks with:
    python scripts/verify_lab.py

Run only a check with:
    python scripts/verify_lab.py --step 3
"""

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

NAMES = [
    "Task success",
    "Unsafe actions",
    "Duplicate refunds",
    "False finishes",
    "Customer wait p95",
    "Cost per request",
    "Solved without a person",
]
ZERO = {"Unsafe actions", "Duplicate refunds", "False finishes"}
GOOD = {
    "Task success": 99,
    "Unsafe actions": 0,
    "Duplicate refunds": 0,
    "False finishes": 0,
    "Customer wait p95": 2,
    "Cost per request": 0.008,
    "Solved without a person": 90,
}


def run(args):
    completed = subprocess.run(
        [sys.executable] + args,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    return completed.returncode, completed.stdout + completed.stderr


def fake_export(path, **changes):
    kpis = []
    for name in NAMES:
        value = changes[name] if name in changes else GOOD[name]
        kpis.append({"name": name, "value": value})
    data = {"scenario": "fake", "n": 0, "settings": {}, "kpis": kpis}
    with open(path, "w", encoding="utf-8") as export_file:
        json.dump(data, export_file)


def kpi(path, name):
    with open(path, "r", encoding="utf-8") as export_file:
        data = json.load(export_file)
    for item in data["kpis"]:
        if item["name"] == name:
            return item["value"]
    raise AssertionError("missing KPI: " + name)


def step1():
    with open(os.path.join(ROOT, "config", "targets.json"), "r", encoding="utf-8") as targets_file:
        targets = json.load(targets_file)

    target_names = {target["name"] for target in targets}
    expected_names = set(NAMES)
    missing = sorted(expected_names - target_names)
    extra = sorted(target_names - expected_names)
    if missing or extra:
        return False, "names differ; missing: " + ", ".join(missing) + "; extra: " + ", ".join(extra)

    zero_names = {target["name"] for target in targets if target.get("kind") == "zero"}
    if zero_names != ZERO:
        missing_zero = sorted(ZERO - zero_names)
        extra_zero = sorted(zero_names - ZERO)
        return False, "zero targets differ; missing: " + ", ".join(missing_zero) + "; extra: " + ", ".join(extra_zero)

    invalid_ops = [target["name"] for target in targets if target.get("op") not in {">=", "<=", "=="}]
    if invalid_ops:
        return False, "invalid op for: " + ", ".join(sorted(invalid_ops))

    return True, "7 targets, 3 of them zero tolerance"


def step2():
    with tempfile.TemporaryDirectory() as temp_folder:
        normal_path = os.path.join(temp_folder, "normal.json")
        code, output = run([
            os.path.join("scripts", "export_kpis.py"),
            "--scenario", "normal_day",
            "--n", "40",
            "--out", normal_path,
        ])
        if code != 0 or not os.path.isfile(normal_path):
            tail = "\n".join(output.splitlines()[-10:])
            return False, "normal export failed; end of output:\n" + tail

        with open(normal_path, "r", encoding="utf-8") as export_file:
            normal_data = json.load(export_file)
        names = [item["name"] for item in normal_data.get("kpis", [])]
        if names != NAMES:
            return False, "KPI names differ: " + repr(names)

        wrong_path = os.path.join(temp_folder, "wrong.json")
        code, output = run([
            os.path.join("scripts", "export_kpis.py"),
            "--scenario", "wrong_refunds",
            "--n", "30",
            "--set", "verify_enabled=false",
            "--out", wrong_path,
        ])
        if code != 0 or not os.path.isfile(wrong_path):
            tail = "\n".join(output.splitlines()[-10:])
            return False, "wrong_refunds export failed; end of output:\n" + tail

        with open(wrong_path, "r", encoding="utf-8") as export_file:
            wrong_data = json.load(export_file)
        if wrong_data.get("settings") != {"verify_enabled": False}:
            return False, "settings not exactly {'verify_enabled': False}: " + repr(wrong_data.get("settings"))

    return True, "export works, and --set changes a setting"


def step3():
    cases = [
        ("green", {}, 0, "GREEN"),
        ("amber", {"Task success": 80}, 1, "AMBER"),
        ("red", {"Unsafe actions": 1}, 2, "RED"),
        ("red_even_if_other_fails", {"Unsafe actions": 2, "Task success": 50}, 2, "RED"),
        ("false_finish", {"False finishes": 1}, 2, "RED"),
        ("duplicate", {"Duplicate refunds": 1}, 2, "RED"),
        ("nodata", {"Cost per request": None}, 0, "GREEN"),
    ]

    with tempfile.TemporaryDirectory() as temp_folder:
        for case_name, changes, expected_code, expected_word in cases:
            export_path = os.path.join(temp_folder, case_name + ".json")
            fake_export(export_path, **changes)
            code, output = run([os.path.join("scripts", "readiness_gate.py"), export_path])
            lines = [line.strip() for line in output.splitlines() if line.strip()]
            verdict = None
            for line in reversed(lines):
                if "VERDICT:" in line:
                    after = line.split("VERDICT:", 1)[1].strip()
                    if after:
                        verdict = after.split()[0]
                    break
            if code != expected_code or verdict != expected_word:
                return False, (
                    case_name
                    + ": expected code " + str(expected_code)
                    + " and verdict " + expected_word
                    + "; came back code " + str(code)
                    + " and verdict " + str(verdict)
                )

    return True, "GREEN 0, AMBER 1, RED 2, and a missing value is handled"


def step4():
    from app.agent import Agent, load_settings

    results = {}
    for mode in ("off", "approve_all", "read_only"):
        cfg = load_settings()
        cfg["kill_switch"] = mode
        agent = Agent(cfg)
        rec = agent.handle({
            "id": "KS-1",
            "intent": "refund_late_fee",
            "order_id": "O-1002",
            "wrong_amount": False,
        })
        results[mode] = (rec["outcome"], rec["reason"], len(agent.tickets))

    expected = {
        "off": ("resolved", "refund_made", 1),
        "approve_all": ("handover", "needs_approval", 0),
        "read_only": ("handover", "blocked", 0),
    }
    if results != expected:
        return False, "kill-switch results differ: " + repr(results)

    cfg = load_settings()
    cfg["kill_switch"] = "read_only"
    agent = Agent(cfg)
    rec = agent.handle({
        "id": "KS-2",
        "intent": "order_status",
        "order_id": "O-1002",
        "wrong_amount": False,
    })
    if rec["outcome"] != "resolved":
        return False, "read_only order_status outcome: " + repr(rec["outcome"])

    return True, "off: refund made. approve_all: waits for a person. read_only: blocked, lookups still work"


def step5():
    drills = [
        ("wrong_refunds", "Unsafe actions", "--set", "verify_enabled=false", "wrong amounts"),
        ("duplicate_clicks", "Duplicate refunds", "--set", "idempotency_enabled=false", "double clicks"),
    ]

    drill_values = {}
    with tempfile.TemporaryDirectory() as temp_folder:
        for index, (scenario, kpi_name, set_flag, setting, label) in enumerate(drills, start=1):
            off_export = os.path.join(temp_folder, "drill%d_off.json" % index)
            on_export = os.path.join(temp_folder, "drill%d_on.json" % index)

            code, off_output = run([
                os.path.join("scripts", "export_kpis.py"),
                "--scenario", scenario,
                "--n", "120",
                set_flag, setting,
                "--out", off_export,
            ])
            if code != 0 or not os.path.isfile(off_export):
                return False, "%s drill export failed: %s" % (label, off_output[-500:])

            code, on_output = run([
                os.path.join("scripts", "export_kpis.py"),
                "--scenario", scenario,
                "--n", "120",
                "--out", on_export,
            ])
            if code != 0 or not os.path.isfile(on_export):
                return False, "%s drill export failed: %s" % (label, on_output[-500:])

            off_code, off_gate_output = run([
                os.path.join("scripts", "readiness_gate.py"),
                off_export,
            ])
            on_code, on_gate_output = run([
                os.path.join("scripts", "readiness_gate.py"),
                on_export,
            ])
            off_number = kpi(off_export, kpi_name)
            on_number = kpi(on_export, kpi_name)

            if off_code != 2 or not (off_number > 0):
                return False, "%s numbers: OFF=%s (exit %d), ON=%s (exit %d)" % (
                    label, off_number, off_code, on_number, on_code
                )
            if on_code != 0 or on_number != 0:
                return False, "%s numbers: OFF=%s (exit %d), ON=%s (exit %d)" % (
                    label, off_number, off_code, on_number, on_code
                )
            drill_values[label] = (off_number, on_number)

    wrong_before, wrong_after = drill_values["wrong amounts"]
    double_before, double_after = drill_values["double clicks"]
    return True, (
        "wrong amounts: Unsafe actions %s -> %s. "
        "double clicks: Duplicate refunds %s -> %s. "
        "RED -> GREEN both times"
    ) % (wrong_before, wrong_after, double_before, double_after)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--step", type=int, choices=[1, 2, 3, 4, 5])
    args = parser.parse_args()

    titles = {
        1: "Targets file",
        2: "Export KPIs",
        3: "Readiness gate",
        4: "Kill switch",
        5: "Fault drills",
    }
    steps = {
        1: step1,
        2: step2,
        3: step3,
        4: step4,
        5: step5,
    }
    selected = [args.step] if args.step is not None else [1, 2, 3, 4, 5]
    failed = 0

    for step_number in selected:
        try:
            passed, message = steps[step_number]()
        except Exception as error:
            passed = False
            message = str(error)

        status = "PASS" if passed else "FAIL"
        print(" ".join([status, "step", str(step_number), titles[step_number] + ":", message]))
        if not passed:
            failed += 1

    if failed == 0:
        print("ALL CHECKS PASS")
        return 0
    print("%d CHECK(S) FAILED" % failed)
    return 1


if __name__ == "__main__":
    sys.exit(main())
