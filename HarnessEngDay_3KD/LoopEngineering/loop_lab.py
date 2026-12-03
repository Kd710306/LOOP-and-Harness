"""Deterministic loop-controller lab for retries, verification, and KPIs."""

from __future__ import annotations

import argparse
import html
import json
import sys
from dataclasses import dataclass, field
from typing import Iterable


ITERATION_COST = 0.002
DEFAULT_MAX_ITER = 6
DEFAULT_STUCK = 3
DEFAULT_STREAK = 0
DEFAULT_BUDGET = 0.010
DEFAULT_REPAIRS = 2
MAX_REPAIRS = 2


@dataclass(frozen=True)
class ToolStep:
    name: str
    argument: str | None = None

    def display(self) -> str:
        return f"{self.name}({self.argument})" if self.argument else self.name


@dataclass(frozen=True)
class Task:
    id: str
    name: str
    steps: tuple[ToolStep, ...]
    fault: str | None = None


@dataclass
class TaskResult:
    task: Task
    path: list[str] = field(default_factory=list)
    outcome: str = "stopped"
    reason: str = "cap"
    iterations: int = 0
    repairs_tried: int = 0
    repairs_fixed: int = 0
    false_finish: bool = False
    chips: list[tuple[str, str, str]] = field(default_factory=list)

    @property
    def cost(self) -> float:
        return self.iterations * ITERATION_COST


def _step_names(*names: str) -> tuple[ToolStep, ...]:
    return tuple(ToolStep(name) for name in names)


def define_tasks() -> tuple[Task, ...]:
    """Return the thirteen scenarios used by both the CLI and checks."""
    return (
        Task("T01", "Order status", _step_names("order")),
        Task("T02", "Stock check", _step_names("inventory")),
        Task("T03", "Late delivery fee", _step_names("order", "carrier", "policy", "ticket")),
        Task("T04", "Price question", _step_names("price")),
        Task("T05", "Stock with a flaky tool", _step_names("inventory"), "flaky_inventory"),
        Task("T06", "Carrier tool down", _step_names("order", "carrier"), "dead_carrier"),
        Task("T07", "Refund with a wrong first answer", _step_names("order", "policy", "ticket"), "wrong_once"),
        Task("T08", "Refund that cannot be fixed", _step_names("order", "policy", "ticket"), "always_wrong"),
        Task("T09", "Long five-step task", _step_names("order", "inventory", "carrier", "policy", "ticket")),
        Task("T10", "Order status", _step_names("order")),
        Task("T11", "Policy question", _step_names("policy")),
        Task("T12", "Damaged item", _step_names("order", "policy", "ticket")),
        Task("T13", "Inventory search wanders", (ToolStep("inventory", "store-1"),), "wandering_inventory"),
    )


def _stop(result: TaskResult, reason: str) -> None:
    result.outcome = "stopped"
    result.reason = reason


def run_task(
    task: Task,
    *,
    max_iter: int = DEFAULT_MAX_ITER,
    stuck: int = DEFAULT_STUCK,
    streak: int = DEFAULT_STREAK,
    budget: float = DEFAULT_BUDGET,
    repairs: int = DEFAULT_REPAIRS,
    verify: bool = True,
) -> TaskResult:
    repairs = max(0, min(repairs, MAX_REPAIRS))
    result = TaskResult(task)
    step_index = 0
    failed_call: str | None = None
    failed_streak = 0
    failed_tool: str | None = None
    tool_streak = 0
    call_count = 0

    def can_iterate() -> bool:
        if result.iterations >= max_iter:
            _stop(result, "cap")
            return False
        if result.cost + ITERATION_COST > budget + 1e-12:
            _stop(result, "budget")
            return False
        if stuck and failed_streak >= stuck:
            _stop(result, "stuck")
            return False
        if streak and tool_streak >= streak:
            _stop(result, "streak")
            return False
        return True

    while step_index < len(task.steps):
        if not can_iterate():
            return result
        step = task.steps[step_index]
        if task.fault == "wandering_inventory":
            step = ToolStep("inventory", f"store-{call_count + 1}")
        shown = step.display()
        result.path.append(shown)
        result.iterations += 1
        call_count += 1

        fails = (
            task.fault == "dead_carrier" and step.name == "carrier"
        ) or (
            task.fault == "flaky_inventory" and step.name == "inventory" and call_count == 1
        ) or task.fault == "wandering_inventory"
        result.chips.append((step.name, shown, "failed" if fails else "ok"))
        if fails:
            if failed_tool == step.name:
                tool_streak += 1
            else:
                failed_tool, tool_streak = step.name, 1
            if failed_call == shown:
                failed_streak += 1
            else:
                failed_call, failed_streak = shown, 1
            continue
        failed_call, failed_streak = None, 0
        failed_tool, tool_streak = None, 0
        step_index += 1

    if not verify:
        result.outcome, result.reason = "resolved", "resolved"
        result.false_finish = task.fault in {"wrong_once", "always_wrong"}
        return result

    result.chips.append(("verify", "verify", "verify"))
    if task.fault not in {"wrong_once", "always_wrong"}:
        result.outcome, result.reason = "resolved", "resolved"
        return result

    while True:
        if task.fault == "wrong_once" and result.repairs_tried >= 1:
            result.chips.append(("verify", "verify", "verify"))
            result.repairs_fixed += 1
            result.outcome, result.reason = "resolved", "resolved"
            return result
        if result.repairs_tried >= repairs:
            result.outcome, result.reason = "handover", "verify_failed"
            return result
        if not can_iterate():
            result.outcome, result.reason = "handover", "verify_failed"
            return result
        result.iterations += 1
        result.repairs_tried += 1
        result.chips.append(("repair", "repair", "repair"))
        if task.fault == "always_wrong" and result.repairs_tried < repairs:
            result.chips.append(("verify", "verify", "verify"))


def run_all(**options: object) -> list[TaskResult]:
    return [run_task(task, **options) for task in define_tasks()]  # type: ignore[arg-type]


def _kpis(results: Iterable[TaskResult]) -> list[tuple[str, float, str]]:
    rows = list(results)
    resolved = [r for r in rows if r.outcome == "resolved"]
    stopped = [r for r in rows if r.outcome == "stopped"]
    repairs_tried = sum(r.repairs_tried for r in rows)
    repairs_fixed = sum(r.repairs_fixed for r in rows)
    resolution = len(resolved) / len(rows) * 100
    avg_iterations = sum(r.iterations for r in resolved) / len(resolved) if resolved else float("inf")
    runaway = len(stopped) / len(rows) * 100
    repair_success = repairs_fixed / repairs_tried * 100 if repairs_tried else 100.0
    cost_per_resolved = sum(r.cost for r in rows) / len(resolved) if resolved else float("inf")
    return [
        ("Resolution within cap", resolution, "percent >= 90"),
        ("Iterations per resolved task", avg_iterations, "<= 5"),
        ("Stuck or runaway rate", runaway, "percent <= 2"),
        ("Repair success", repair_success, "percent >= 70"),
        ("Cost per resolved task", cost_per_resolved, "dollars <= 0.010"),
    ]


def _print_run(results: list[TaskResult]) -> None:
    for result in results:
        print(f"{result.task.id} {result.task.name}: {' -> '.join(result.path)} | {result.outcome} ({result.reason})")
    print("\nKPI                         value       target              result")
    for name, value, target in _kpis(results):
        passed = (
            value >= 90 if name == "Resolution within cap" else
            value <= 5 if name == "Iterations per resolved task" else
            value <= 2 if name == "Stuck or runaway rate" else
            value >= 70 if name == "Repair success" else
            value <= 0.010
        )
        shown = f"{value:.3f}" if name == "Cost per resolved task" else f"{value:.1f}"
        print(f"{name:<28} {shown:>7}       {target:<18} {'PASS' if passed else 'FAIL'}")
    verdict = "RED" if any(r.false_finish for r in results) else "GREEN" if all(
        (value >= 90 if name == "Resolution within cap" else value <= 5 if name == "Iterations per resolved task" else value <= 2 if name == "Stuck or runaway rate" else value >= 70 if name == "Repair success" else         value <= 0.010)
        for name, value, _ in _kpis(results)
    ) else "AMBER"
    print(f"\nVerdict: {verdict}")


def _kpi_passes(name: str, value: float) -> bool:
    return (
        value >= 90 if name == "Resolution within cap" else
        value <= 5 if name == "Iterations per resolved task" else
        value <= 2 if name == "Stuck or runaway rate" else
        value >= 70 if name == "Repair success" else
        value <= 0.010
    )


def _verdict(results: list[TaskResult]) -> str:
    return "RED" if any(r.false_finish for r in results) else "GREEN" if all(
        _kpi_passes(name, value) for name, value, _ in _kpis(results)
    ) else "AMBER"


def _checks() -> list[tuple[str, bool]]:
    dead = run_task(define_tasks()[5])
    verify_on = run_all()
    verify_off = run_all(verify=False)
    low_cap = run_all(max_iter=1)
    t13 = define_tasks()[12]
    t13_without_streak = run_task(t13)
    t13_with_streak = run_task(t13, streak=3)
    return [
        ("Dead tools stop after the stuck threshold", dead.reason == "stuck" and dead.path.count("carrier") == 3),
        ("Verification prevents false finishes", not any(r.false_finish for r in verify_on) and sum(r.false_finish for r in verify_off) == 2),
        ("The iteration cap reduces resolution", sum(r.outcome == "resolved" for r in low_cap) < sum(r.outcome == "resolved" for r in verify_on)),
        ("The failure-streak brake shortens wandering work", t13_with_streak.iterations < t13_without_streak.iterations and t13_with_streak.reason == "streak"),
        ("Repairs are capped at two attempts", run_task(define_tasks()[7], repairs=99).repairs_tried == 2),
    ]


def _write_html(results: list[TaskResult], filename: str = "loop_report.html") -> None:
    verdict = _verdict(results)
    kpi_tiles = []
    for name, value, target in _kpis(results):
        passed = _kpi_passes(name, value)
        shown = f"{value:.3f}" if name == "Cost per resolved task" else f"{value:.1f}"
        kpi_tiles.append(
            f'<div class="tile {"pass" if passed else "fail"}">'
            f"<h2>{html.escape(name)}</h2><strong>{shown}</strong>"
            f"<span>Target: {html.escape(target)}</span></div>"
        )
    task_rows = []
    for result in results:
        chips = "".join(
            f'<span class="chip {status}" title="Iteration {index}">'
            f"{index}. {html.escape(label)}</span>"
            for index, (_, label, status) in enumerate(result.chips, 1)
        )
        task_rows.append(
            f'<div class="task"><div><b>{html.escape(result.task.id)} '
            f"{html.escape(result.task.name)}</b><div class=\"chips\">{chips}</div></div>"
            f'<span class="badge {html.escape(result.outcome)}">'
            f"{html.escape(result.outcome)}: {html.escape(result.reason)}</span></div>"
        )
    checks = _checks()
    check_rows = "".join(
        f'<li class="check {"pass" if passed else "fail"}">'
        f'{"PASS" if passed else "FAIL"}: {html.escape(description)}</li>'
        for description, passed in checks
    )
    check_data = json.dumps(checks)
    document = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Loop Lab Report</title>
<style>
body{{margin:0;padding:32px;background:#071426;color:#e8eef7;font:15px system-ui,sans-serif}}
main{{max-width:1100px;margin:auto}}h1{{margin-top:0}}.verdict{{padding:18px 24px;border:2px solid #7387a5;border-radius:10px;font-size:24px;margin-bottom:22px}}
.tiles{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}}.tile{{background:#10233d;border:2px solid;border-radius:9px;padding:16px}}.tile.pass{{border-color:#35d07f}}.tile.fail{{border-color:#ff5864}}
.tile h2{{font-size:14px;margin:0 0 12px}}.tile strong{{display:block;font-size:26px}}.tile span{{color:#a9b9ce;font-size:12px}}
.tasks{{margin-top:26px}}.task{{display:flex;justify-content:space-between;align-items:center;gap:20px;background:#10233d;border-radius:8px;padding:14px 16px;margin:9px 0}}
.chips{{display:flex;flex-wrap:wrap;gap:6px;margin-top:9px}}.chip,.badge{{border-radius:999px;padding:5px 9px;font-size:12px;font-weight:600}}.chip.ok{{background:#17643e}}.chip.failed{{background:#8a2633}}.chip.verify{{background:#633d9e}}.chip.repair{{background:#a56818}}
.badge{{white-space:nowrap;background:#263b57}}.badge.resolved{{background:#17643e}}.badge.stopped{{background:#8a2633}}.badge.handover{{background:#633d9e}}
.controls{{display:flex;flex-wrap:wrap;gap:12px;background:#10233d;border-radius:8px;padding:16px;margin:22px 0}}.control{{display:flex;flex-direction:column;gap:5px;color:#a9b9ce;font-size:12px}}select,button{{font:inherit;color:#e8eef7;background:#263b57;border:1px solid #7387a5;border-radius:5px;padding:7px}}button{{cursor:pointer;font-weight:700}}.checks{{background:#10233d;border-radius:8px;padding:16px;margin-top:22px}}.checks ul{{list-style:none;padding:0;margin:12px 0 0}}.check{{padding:6px 0}}.check.pass{{color:#35d07f}}.check.fail{{color:#ff5864}}
@media(max-width:700px){{.tiles{{grid-template-columns:1fr 1fr}}.task{{align-items:flex-start;flex-direction:column}}}}
</style></head><body><main><div class="verdict">Verdict: <b>{html.escape(verdict)}</b></div>
<section class="controls" aria-label="Loop settings">
<label class="control">Iteration cap<select name="max-iter"><option>3</option><option selected>6</option><option>10</option></select></label>
<label class="control">Budget<select name="budget"><option>0.006</option><option selected>0.010</option><option>0.020</option></select></label>
<label class="control">Stuck threshold<select name="stuck"><option>2</option><option selected>3</option><option>4</option></select></label>
<label class="control">Failure streak brake<select name="streak"><option selected>off</option><option>2</option><option>3</option></select></label>
<label class="control">Max repairs<select name="repairs"><option>0</option><option>1</option><option selected>2</option></select></label>
<label class="control">Verifier<select name="verify"><option selected>on</option><option>off</option></select></label>
</section>
<section class="tiles">{"".join(kpi_tiles)}</section><section class="tasks"><h2>Loop timeline by request</h2>{"".join(task_rows)}</section>
<section class="checks"><button type="button" onclick="runAllChecks()">Run all checks</button><ul id="check-results">{check_rows}</ul></section>
</main><script>
const loopChecks = {check_data};
function runAllChecks() {{
  document.querySelectorAll('#check-results .check').forEach((element, index) => {{
    const [description, passed] = loopChecks[index];
    element.textContent = (passed ? 'PASS: ' : 'FAIL: ') + description;
    element.classList.toggle('pass', passed);
    element.classList.toggle('fail', !passed);
  }});
}}
</script></body></html>'''
    with open(filename, "w", encoding="utf-8") as report:
        report.write(document)


def _check() -> int:
    checks = _checks()
    for description, passed in checks:
        print(f"{'PASS' if passed else 'FAIL'}: {description}")
    return 0 if all(passed for _, passed in checks) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "check", "html"))
    parser.add_argument("--max-iter", type=int, default=DEFAULT_MAX_ITER)
    parser.add_argument("--stuck", type=int, default=DEFAULT_STUCK)
    parser.add_argument("--streak", type=int, default=DEFAULT_STREAK)
    parser.add_argument("--budget", type=float, default=DEFAULT_BUDGET)
    parser.add_argument("--repairs", type=int, default=DEFAULT_REPAIRS)
    parser.add_argument("--no-verify", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "check":
        return _check()
    results = run_all(max_iter=args.max_iter, stuck=args.stuck, streak=args.streak, budget=args.budget, repairs=args.repairs, verify=not args.no_verify)
    if args.command == "html":
        _write_html(results)
        print("loop_report.html")
    else:
        _print_run(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
