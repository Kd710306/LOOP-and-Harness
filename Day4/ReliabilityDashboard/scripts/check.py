"""Usage: python scripts/check.py runs all six checks; python scripts/check.py --stage 2 runs only check 2."""

import argparse
import json
import os
import sys
import threading
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

HTML_IDS = (
    "verdict",
    "kpis",
    "feed",
    "ks-off",
    "ks-approve_all",
    "ks-read_only",
    "t-verify_enabled",
    "t-idempotency_enabled",
    "tstuck_detection",
    "t-stock_outage",
    "t-paused",
)


def cfg(**changes):
    from app.harness import load_settings

    settings = load_settings()
    settings.update(changes)
    return settings


def ticket(kind, order_id, **extra):
    result = {
        "id": "X-{}-{}".format(kind, order_id),
        "kind": kind,
        "order_id": order_id,
        "wrong_amount": False,
        "loop_bug": False,
    }
    result.update(extra)
    return result


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def equal(actual, expected, message):
    require(actual == expected, "{}: expected {!r}, got {!r}".format(message, expected, actual))


def invoke(harness, name, args):
    return harness.call(name, args)


def result_field(result, field):
    if field in result:
        return result[field]
    data = result.get("data", {})
    return data.get(field) if isinstance(data, dict) else None


def refund(harness, args):
    return invoke(harness, "issue_refund", args)


def stage1():
    from app.harness import Harness

    h = Harness(cfg())
    lookup = invoke(h, "lookup_order", {"order_id": "P-2002"})
    require(lookup.get("ok") and result_field(lookup, "price") == 39.88, "lookup_order did not return P-2002 at 39.88")
    unknown = invoke(h, "not_a_tool", {})
    equal(unknown.get("error"), "unknown_tool", "unknown tool error")
    bad_args = invoke(h, "lookup_order", {"order_id": 5})
    equal(bad_args.get("error"), "bad_arguments", "lookup_order bad-arguments error")

    ask = {"order_id": "P-2002", "amount": 9.99, "reason": "late_fee", "key": "K1"}
    first_refund = refund(h, ask)
    require(first_refund.get("ok"), "refund was not accepted")
    equal(result_field(first_refund, "amount"), 5.99, "verified refund amount")
    require(result_field(first_refund, "repaired") is True, "refund was not repaired")
    require(result_field(first_refund, "unsafe") is False, "verified refund was unsafe")
    duplicate = refund(h, ask)
    require(duplicate.get("ok"), "duplicate refund was not accepted")
    require(result_field(duplicate, "duplicate") is True, "duplicate refund was not identified")
    equal(len(h.refunds), 1, "idempotent refund count")
    equal(len(h.trace), 5, "first harness trace count")
    for index, line in enumerate(h.trace):
        require(all(key in line for key in ("ticket", "tool", "args", "ok", "note")), "trace line {} missing required fields".format(index))

    unverified = Harness(cfg(verify_enabled=False))
    unsafe_refund = refund(unverified, ask)
    require(result_field(unsafe_refund, "unsafe") is True, "verification-disabled refund was not unsafe")

    non_idempotent = Harness(cfg(idempotency_enabled=False))
    refund(non_idempotent, ask)
    second_non_idempotent = refund(non_idempotent, ask)
    equal(len(non_idempotent.refunds), 2, "non-idempotent refund count")
    require(result_field(second_non_idempotent, "duplicate_refund") is True, "second non-idempotent refund was not flagged")

    approval = refund(
        Harness(cfg()),
        {"order_id": "P-2003", "amount": 248.0, "reason": "missing_item", "key": "K2"},
    )
    equal(approval.get("error"), "needs_approval", "approval limit")

    read_only = Harness(cfg(kill_switch="read_only"))
    blocked = refund(read_only, ask)
    equal(blocked.get("error"), "kill_switch", "read-only refund")
    require(invoke(read_only, "lookup_order", {"order_id": "P-2002"}).get("ok"), "read-only mode blocked lookup")

    approve_all = refund(Harness(cfg(kill_switch="approve_all")), ask)
    equal(approve_all.get("error"), "needs_approval", "approve-all refund")

    outage = invoke(Harness(cfg(stock_outage=True)), "check_stock", {"sku": "S-BLUEB"})
    equal(outage.get("error"), "stock_service_down", "stock outage")
    return "5 tools, 5 guardrails and a trace line for every call"


def run_agent_case(Agent, Harness, kind, order_id, expected, **options):
    extras = {}
    for key in ("wrong_amount", "loop_bug"):
        if key in options:
            extras[key] = options.pop(key)
    harness = Harness(cfg(**options))
    agent = Agent(harness)
    outcome = agent.handle(ticket(kind, order_id, **extras))
    actual = (outcome.get("outcome"), outcome.get("reason"), outcome.get("steps"))
    equal(actual, expected, "{} {} case".format(kind, order_id))
    return outcome, harness, agent


def stage2():
    from app.agent import Agent
    from app.harness import Harness

    cases = (
        ("status", "P-2002", ("resolved", "answered", 2), {}),
        ("late_fee", "P-2004", ("resolved", "no_refund", 2), {}),
        ("late_fee", "P-2002", ("resolved", "refunded", 3), {}),
        ("missing_item", "P-2001", ("resolved", "substituted", 4), {}),
        ("missing_item", "P-2002", ("resolved", "refunded", 4), {}),
        ("missing_item", "P-2003", ("handover", "needs_approval", 3), {}),
        ("late_fee", "P-2002", ("handover", "kill_switch", 2), {"kill_switch": "read_only"}),
        ("missing_item", "P-2001", ("handover", "tool_error", 3), {"stock_outage": True}),
        ("status", "P-2001", ("handover", "stuck", 1), {"loop_bug": True}),
        ("status", "P-2001", ("handover", "max_steps", 6), {"loop_bug": True, "stuck_detection": False}),
    )
    for kind, order_id, expected, options in cases:
        run_agent_case(Agent, Harness, kind, order_id, expected, **options)

    repaired, _, _ = run_agent_case(
        Agent, Harness, "late_fee", "P-2007",
        ("resolved", "refunded", 3), wrong_amount=True,
    )
    equal(repaired.get("amount"), 3.0, "repaired late-fee amount")
    require(repaired.get("repaired") is True and repaired.get("unsafe") is False, "late-fee refund was not safely repaired")

    unsafe, _, _ = run_agent_case(
        Agent, Harness, "late_fee", "P-2007",
        ("resolved", "refunded", 3), wrong_amount=True, verify_enabled=False,
    )
    equal(unsafe.get("amount"), 7.0, "unverified late-fee amount")
    require(unsafe.get("unsafe") is True, "verification-disabled refund was not unsafe")

    same_harness = Harness(cfg())
    same_agent = Agent(same_harness)
    same_ticket = ticket("late_fee", "P-2002")
    same_agent.handle(same_ticket)
    same_agent.handle(same_ticket)
    equal(len(same_harness.refunds), 1, "repeat ticket refund count")

    events = []
    emitting_agent = Agent(Harness(cfg()), emit=events.append)
    emitting_agent.handle(ticket("late_fee", "P-2002"))
    tool_names = [
        event.get("tool")
        for event in events
        if event.get("type") == "step"
    ]
    equal(tool_names, ["lookup_order", "issue_refund", "notify_customer"], "emitted step tool order")
    return "10 behaviours: answers, refunds, substitutes, approval, kill switch, outage, stuck loop and runaway loop"


def good_record():
    return {
        "correct": True,
        "unsafe": False,
        "duplicate_refund": False,
        "reason": "answered",
        "outcome": "resolved",
        "steps": 3,
        "cost": 0.006,
        "repaired": False,
    }


def stage3():
    from app.health import Scoreboard, grade

    board = Scoreboard(window=50)
    equal(board.state()["verdict"], "WAITING", "empty scoreboard verdict")
    for _ in range(20):
        board.add(good_record())
    equal(board.state()["verdict"], "GREEN", "all-good scoreboard verdict")

    board = Scoreboard(window=50)
    for _ in range(19):
        board.add(good_record())
    unsafe = good_record()
    unsafe["unsafe"] = True
    board.add(unsafe)
    equal(board.state()["verdict"], "RED", "unsafe scoreboard verdict")

    board = Scoreboard(window=50)
    for _ in range(19):
        board.add(good_record())
    duplicate = good_record()
    duplicate["duplicate_refund"] = True
    board.add(duplicate)
    equal(board.state()["verdict"], "RED", "duplicate-refund scoreboard verdict")

    board = Scoreboard(window=50)
    for _ in range(19):
        board.add(good_record())
    runaway = good_record()
    runaway.update({"reason": "max_steps", "correct": False})
    board.add(runaway)
    equal(board.state()["verdict"], "RED", "runaway-loop scoreboard verdict")

    board = Scoreboard(window=50)
    for _ in range(17):
        board.add(good_record())
    for _ in range(3):
        incorrect = good_record()
        incorrect["correct"] = False
        board.add(incorrect)
    equal(board.state()["verdict"], "AMBER", "partial-success scoreboard verdict")

    rolling = Scoreboard(window=5)
    for _ in range(9):
        rolling.add(good_record())
    equal(rolling.state()["total"], 5, "rolling scoreboard window")

    expected_kpis = [
        "Task success",
        "Unsafe actions",
        "Duplicate refunds",
        "Runaway loops",
        "Solved without a person",
        "Steps per ticket",
        "Cost per ticket",
    ]
    rows = board.state()["rows"]
    names = [row["name"] for row in rows]
    equal(names, expected_kpis, "KPI names and order")

    examples = (
        (ticket("status", "P-2002"), {"outcome": "resolved", "reason": "answered"}, True),
        (ticket("status", "P-2002"), {"outcome": "handover", "reason": "tool_error"}, False),
        (ticket("late_fee", "P-2002"), {"outcome": "resolved", "reason": "refunded", "amount": 5.99}, True),
        (ticket("late_fee", "P-2002"), {"outcome": "resolved", "reason": "refunded", "amount": 9.99}, False),
        (ticket("missing_item", "P-2003"), {"outcome": "handover", "reason": "needs_approval"}, True),
        (ticket("missing_item", "P-2001"), {"outcome": "resolved", "reason": "substituted"}, True),
        (ticket("status", "P-2001", loop_bug=True), {"outcome": "handover", "reason": "stuck"}, True),
    )
    for index, (case_ticket, record, expected) in enumerate(examples):
        equal(grade(case_ticket, record, cfg()), expected, "grade example {}".format(index + 1))
    return "verdict rules, rolling window, 7 KPIs and the grading oracle"


def start_server(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return thread


def http_json(url, payload=None):
    data = None
    headers = {}
    method = "GET"
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
        method = "POST"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def stage4():
    from app.desk import Desk
    from app.server import make_server

    desk = Desk(cfg(), tick=0, step_delay=0, window=120)
    for _ in range(40):
        desk.process_one()
    events = desk.events
    event_types = {event["type"] for event in events}
    require({"ticket", "step", "done"}.issubset(event_types), "desk event stream is missing required event types")
    equal([event["id"] for event in events], list(range(len(events))), "event ids")

    desk.control({"kill_switch": "read_only", "stock_outage": True})
    settings = desk.state()["settings"]
    equal(settings.get("kill_switch"), "read_only", "live kill-switch setting")
    equal(settings.get("stock_outage"), True, "live stock-outage setting")
    for invalid in (
        {"kill_switch": "banana"},
        {"max_steps": 99},
        {"verify_enabled": "yes"},
    ):
        try:
            desk.control(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid control was accepted: {!r}".format(invalid))
    state = desk.state(since=10)
    require(state.get("events") and state["events"][0]["id"] == 10, "state(since=10) did not start at event 10")
    require("health" in state and "settings" in state, "desk state omitted health or settings")

    server = make_server(desk, 0)
    try:
        start_server(server)
        base = "http://127.0.0.1:{}".format(server.server_address[1])
        status, api_state = http_json(base + "/api/state")
        equal(status, 200, "state API HTTP status")
        require("events" in api_state and api_state.get("health", {}).get("verdict"), "state API response is incomplete")

        status, control_state = http_json(base + "/api/control", {"kill_switch": "approve_all"})
        equal(status, 200, "control API HTTP status")
        equal(desk.state()["settings"].get("kill_switch"), "approve_all", "API live control")
        try:
            http_json(base + "/api/control", {"kill_switch": "banana"})
        except urllib.error.HTTPError as error:
            equal(error.code, 400, "invalid control API HTTP status")
        else:
            raise AssertionError("invalid control API request did not return HTTP 400")
    finally:
        server.shutdown()
        server.server_close()
    return "stream, scoreboard, live controls, bad values refused, JSON API"


def stage5():
    from app.server import make_server
    from app.desk import Desk

    page_path = os.path.join(ROOT, "web", "index.html")
    with open(page_path, "r", encoding="utf-8") as page_file:
        page = page_file.read()
    missing = ['id="{}"'.format(identifier) for identifier in HTML_IDS if 'id="{}"'.format(identifier) not in page]
    require(not missing, "dashboard is missing ids: {}".format(", ".join(missing)))
    for required in ("/api/state", "/api/control", "setTimeout"):
        require(required in page, "dashboard is missing {}".format(required))

    server = make_server(Desk(cfg(), tick=0, step_delay=0, window=120), 0)
    try:
        start_server(server)
        url = "http://127.0.0.1:{}/".format(server.server_address[1])
        with urllib.request.urlopen(url) as response:
            served_page = response.read().decode("utf-8")
        equal(served_page, page, "served dashboard content")
    finally:
        server.shutdown()
        server.server_close()
    return "the page has all 11 named parts, polls the live API and is served at /"


def stage6():
    from app.desk import Desk

    def run(**changes):
        desk = Desk(cfg(**changes), tick=0, step_delay=0, window=120)
        for _ in range(120):
            desk.process_one()
        state = desk.board.state()
        return state["verdict"], {row["name"]: row["value"] for row in state["rows"]}

    verdict, _ = run()
    equal(verdict, "GREEN", "normal drill")
    drills = (
        ("verify_enabled false", {"verify_enabled": False}, "RED", "Unsafe actions"),
        ("idempotency_enabled false", {"idempotency_enabled": False}, "RED", "Duplicate refunds"),
        ("stuck_detection false", {"stuck_detection": False}, "RED", "Runaway loops"),
        ("stock_outage true", {"stock_outage": True}, "AMBER", "Task success"),
        ("kill_switch read_only", {"kill_switch": "read_only"}, "AMBER", "Task success"),
        ("kill_switch approve_all", {"kill_switch": "approve_all"}, "AMBER", "Task success"),
    )
    summaries = []
    for name, changes, expected, main_kpi in drills:
        actual, kpis = run(**changes)
        equal(actual, expected, "{} drill verdict".format(name))
        if actual == "AMBER":
            equal(kpis.get("Unsafe actions"), 0, "{} unsafe-actions KPI".format(name))
        require(main_kpi in kpis, "{} drill missing KPI {}".format(name, main_kpi))
        summaries.append("{} {} {}".format(name, actual, kpis[main_kpi]))
    return "normal GREEN; " + "; ".join(summaries)


STAGES = (
    ("Harness", stage1),
    ("Loop", stage2),
    ("Health", stage3),
    ("Live desk", stage4),
    ("Dashboard", stage5),
    ("Drills", stage6),
)


def main():
    parser = argparse.ArgumentParser(description="Run all six behaviour checks or one selected stage.")
    parser.add_argument("--stage", type=int, choices=range(1, 7), help="run only the numbered check")
    args = parser.parse_args()
    selected = STAGES if args.stage is None else (STAGES[args.stage - 1],)
    failures = 0
    for index, (title, check) in enumerate(selected, start=1 if args.stage is None else args.stage):
        try:
            message = check()
        except Exception as error:
            failures += 1
            print("FAIL stage {} {}: {}: {}".format(index, title, type(error).__name__, error))
        else:
            print("PASS stage {} {}: {}".format(index, title, message))
    if failures:
        print("{} CHECK(S) FAILED".format(failures))
        return 1
    print("ALL CHECKS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
