import argparse
import json
import sys
from pathlib import Path


project_folder = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project_folder))

from app.simulator import run_scenario


def parse_value(value):
    if value == "true":
        return True
    if value == "false":
        return False
    if value.isdigit():
        return int(value)
    return value


def parse_settings(items):
    settings = {}
    for item in items or []:
        key, separator, value = item.partition("=")
        if separator:
            settings[key] = parse_value(value)
    return settings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", default="normal_day")
    parser.add_argument("--n", type=int, default=120)
    parser.add_argument("--set", action="append", default=[])
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    settings = parse_settings(args.set)
    result = run_scenario(args.scenario, args.n, settings)
    result["scenario"] = args.scenario
    result["n"] = args.n
    result["settings"] = settings

    output_path = Path(args.out)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as output_file:
        json.dump(result, output_file, indent=2)

    settings_label = settings if settings else "default"
    print(
        "saved "
        + str(output_path)
        + " ("
        + args.scenario
        + ", "
        + str(args.n)
        + " requests, settings "
        + str(settings_label)
        + ")"
    )


if __name__ == "__main__":
    main()
