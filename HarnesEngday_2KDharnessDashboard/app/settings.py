"""Load the shared harness configuration."""

import json
from pathlib import Path
from typing import Any


CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "harness_config.json"


def load_config() -> dict[str, Any]:
    """Read the repository's harness configuration."""
    with CONFIG_PATH.open(encoding="utf-8") as config_file:
        return json.load(config_file)


HARNESS_CONFIG = load_config()
