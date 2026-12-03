"""Report whether required environment variables are set without exposing values."""

import os

from dotenv import load_dotenv


ENV_VARIABLES = (
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "OPENAI_MODELS",
    "MAX_OPENAI_CALLS",
)


def main() -> None:
    """Load the project environment and report variable presence and lengths."""
    load_dotenv()
    for name in ENV_VARIABLES:
        value = os.getenv(name)
        if value is None:
            print(f"{name}: missing")
        else:
            print(f"{name}: set (length: {len(value)})")


if __name__ == "__main__":
    main()
