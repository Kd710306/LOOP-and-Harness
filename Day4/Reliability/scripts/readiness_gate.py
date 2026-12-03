import argparse
import json
import sys
from pathlib import Path


script_folder = Path(__file__).resolve().parent
project_folder = script_folder.parent
default_targets = project_folder / "config" / "targets.json"


def compare(value, op, limit):
    if op == ">=":
        return value >= limit
    if op == "<=":
        return value <= limit
    if op == "==":
        return value == limit
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("export_file")
    parser.add_argument("--targets", default=str(default_targets))
    args = parser.parse_args()

    with open(args.export_file, "r", encoding="utf-8") as export_file:
        export = json.load(export_file)
    with open(args.targets, "r", encoding="utf-8") as targets_file:
        targets_config = json.load(targets_file)

    kpi_values = {
        item["name"]: item["value"]
        for item in export.get("kpis", [])
        if "name" in item
    }

    print(
        "Readiness gate: "
        + str(export.get("scenario", "unknown"))
        + ", "
        + str(export.get("n", 0))
        + " requests"
    )

    statuses = []
    for target in targets_config["targets"]:
        name = target["name"]
        value = kpi_values.get(name)

        if value is None:
            status = "NO DATA"
        elif compare(value, target["op"], target["limit"]):
            status = "PASS"
        else:
            status = "FAIL"

        statuses.append((target, status))
        print(
            status
            + " "
            + name
            + " "
            + str(value)
            + " target "
            + target["op"]
            + " "
            + str(target["limit"])
            + " ("
            + target["kind"]
            + ")"
        )

    failed_zero = any(
        target["kind"] == "zero" and status == "FAIL"
        for target, status in statuses
    )
    failed_any = any(status == "FAIL" for _, status in statuses)

    if failed_zero:
        verdict = "RED"
        exit_code = 2
    elif failed_any:
        verdict = "AMBER"
        exit_code = 1
    else:
        verdict = "GREEN"
        exit_code = 0

    print("VERDICT: " + verdict)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
