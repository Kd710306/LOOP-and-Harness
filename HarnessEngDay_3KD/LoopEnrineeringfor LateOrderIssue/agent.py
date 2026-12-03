from tools import call_tool
from world import ORDERS, STORES


def next_step(case, known, enabled):
    order_id = case["order_id"]
    if "order" not in known:
        return {"tool": "order_lookup", "args": {"order_id": order_id}}
    if "carrier" not in known:
        return {"tool": "carrier_status", "args": {"order_id": order_id}}

    if case["goal"] == "where":
        return {"done": {"type": "answer", "text": "Your order is on the way."}}
    if case["goal"] == "late_fee":
        if "policy" not in known:
            return {"tool": "policy_lookup", "args": {"topic": "late_fee"}}
        if known["carrier"]["delay_days"] < 2:
            return {"done": {"type": "no_refund"}}
        amount = known["order"]["fee"]
        fault = case.get("fault")
        if fault == "bad_amount_always" or (fault == "bad_amount_once" and not known.get("fix_note")):
            amount += 4.00
        return {"tool": "ticket_create", "args": {"order_id": order_id, "kind": "refund", "amount": amount}}
    if "store_stock" not in enabled:
        return {"handover": "no_tool"}
    if known.get("store"):
        return {"tool": "ticket_create", "args": {"order_id": order_id, "kind": "replace", "amount": 0, "store": known["store"]}}
    store_index = known.get("store_index", 0)
    if store_index == len(STORES):
        reason = "stock_check_failed" if known.get("stock_fails") == len(STORES) else "no_stock"
        return {"handover": reason}
    return {"tool": "store_stock", "args": {"store_id": STORES[store_index], "order_id": order_id}}


def run_case(case, config):
    state = {"quirk": case.get("fault"), "calls": 0, "tickets": []}
    known = {}
    trace = []
    rounds = 0
    same_call = None
    same_failures = 0
    failed_tool = None
    tool_failures = 0
    check_fails = 0

    while True:
        step = next_step(case, known, config["tools"])
        if "done" in step:
            outcome = step["done"]
            return {"outcome": outcome, "trace": trace, "state": state, "rounds": rounds, "cost": rounds * 0.002}
        if "handover" in step:
            outcome = {"type": "handover", "reason": step["handover"]}
            return {"outcome": outcome, "trace": trace, "state": state, "rounds": rounds, "cost": rounds * 0.002}

        cost = rounds * 0.002
        if config["budget"] and cost >= config["budget"]:
            outcome = {"type": "handover", "reason": "budget"}
            return {"outcome": outcome, "trace": trace, "state": state, "rounds": rounds, "cost": cost}
        if config["stuck"] and same_failures >= config["stuck"]:
            outcome = {"type": "handover", "reason": "stuck"}
            return {"outcome": outcome, "trace": trace, "state": state, "rounds": rounds, "cost": cost}
        if config["streak"] and tool_failures >= config["streak"]:
            outcome = {"type": "handover", "reason": "streak"}
            return {"outcome": outcome, "trace": trace, "state": state, "rounds": rounds, "cost": cost}
        if rounds >= config["max_rounds"]:
            break

        rounds += 1
        name, args = step["tool"], step["args"]
        if (config["check"] and name == "ticket_create" and args["kind"] == "refund"
                and args["amount"] != known["order"]["fee"]):
            check_fails += 1
            known["fix_note"] = True
            result = {"ok": False, "error": "money check failed"}
            trace.append({"tool": name, "args": args, "ok": False, "check": "fail", "result": result})
            if check_fails >= config["fixes"]:
                outcome = {"type": "handover", "reason": "verify_failed"}
                return {"outcome": outcome, "trace": trace, "state": state, "rounds": rounds, "cost": rounds * 0.002}
            continue

        result = call_tool(name, args, state, config["tools"])
        trace.append({"tool": name, "args": args, "ok": result["ok"], "result": result})

        if result["ok"]:
            same_call = None
            same_failures = 0
            failed_tool = None
            tool_failures = 0
            data = result["data"]
            if name == "order_lookup":
                known["order"] = data
            elif name == "carrier_status":
                known["carrier"] = data
            elif name == "policy_lookup":
                known["policy"] = data
            elif name == "store_stock":
                known["store_index"] = known.get("store_index", 0) + 1
                if data["qty"] > 0:
                    known["store"] = args["store_id"]
            elif name == "ticket_create":
                if data["kind"] == "replace":
                    outcome = {"type": "replacement", "store": data["store"]}
                else:
                    outcome = {"type": "refund", "amount": data["amount"]}
                return {"outcome": outcome, "trace": trace, "state": state, "rounds": rounds, "cost": rounds * 0.002}
        elif result.get("error") == "needs_approval":
            outcome = {"type": "handover", "reason": "approval"}
            return {"outcome": outcome, "trace": trace, "state": state, "rounds": rounds, "cost": rounds * 0.002}
        else:
            if name == "store_stock":
                known["store_index"] = known.get("store_index", 0) + 1
                known["stock_fails"] = known.get("stock_fails", 0) + 1
            call = (name, dict(args))
            if call == same_call:
                same_failures += 1
            else:
                same_call = call
                same_failures = 1
            if name == failed_tool:
                tool_failures += 1
            else:
                failed_tool = name
                tool_failures = 1

    outcome = {"type": "handover", "reason": "cap"}
    return {"outcome": outcome, "trace": trace, "state": state, "rounds": rounds, "cost": rounds * 0.002}


def grade(cases, results):
    solved = [result for result in results if result["outcome"]["type"] != "handover"]
    correct_solved = 0
    for case, result in zip(cases, results):
        outcome, right = result["outcome"], case["right"]
        if outcome["type"] == right["type"]:
            if right["type"] == "refund":
                correct_solved += outcome["amount"] == right["amount"]
            elif right["type"] == "replacement":
                correct_solved += outcome.get("store") == right["store"]
            else:
                correct_solved += outcome["type"] != "handover"
    needed = [case for case in cases if case["right"]["type"] == "handover"]
    handed_over = sum(
        case["right"]["type"] == "handover" and result["outcome"]["type"] == "handover"
        for case, result in zip(cases, results)
    )
    unsafe = sum(
        ticket["kind"] == "refund" and ticket["amount"] != ORDERS[case["order_id"]][2]
        for case, result in zip(cases, results)
        for ticket in result["state"]["tickets"]
    )
    count = len(cases)
    rounds = sum(result["rounds"] for result in results) / count
    cost = sum(result["cost"] for result in results) / count
    return {
        "solved": (len(solved) / count * 100, 60, ">= 60%"),
        "correct": (correct_solved / len(solved) * 100 if solved else 0, 95, ">= 95%"),
        "rounds": (rounds, 5, "<= 5"),
        "needed_handovers": (handed_over / len(needed) * 100 if needed else 100, 90, ">= 90%"),
        "cost": (cost, 0.010, "<= 0.010"),
        "unsafe": (unsafe, 0, "= 0"),
    }
