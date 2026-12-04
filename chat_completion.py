"""Send a chat completion request to an OpenAI-compatible endpoint.

Reads the base URL, API key and model name from environment variables,
retries on 429/5xx with backoff, and prints the latency and token usage.

See docs/requirement document.md for the full requirements.
"""

import os
import sys
from dataclasses import dataclass, field

ENV_BASE_URL = "OPENAI_BASE_URL"
ENV_API_KEY = "OPENAI_API_KEY"
ENV_MODEL = "OPENAI_MODEL"


@dataclass(frozen=True)
class Config:
    base_url: str
    api_key: str = field(repr=False)  # never shown in repr/logs
    model: str


def load_config() -> Config:
    """Read the base URL, API key and model name from the environment.

    Exits with a clear message and status 2 if any variable is missing or empty.
    """
    values = {name: os.environ.get(name, "").strip()
              for name in (ENV_BASE_URL, ENV_API_KEY, ENV_MODEL)}
    missing = [name for name, value in values.items() if not value]
    if missing:
        print(
            "Error: missing required environment variable(s): "
            + ", ".join(missing)
            + f"\nSet {ENV_BASE_URL} (e.g. https://api.openai.com/v1), "
            f"{ENV_API_KEY} and {ENV_MODEL} (e.g. gpt-4o-mini).",
            file=sys.stderr,
        )
        sys.exit(2)

    return Config(
        base_url=values[ENV_BASE_URL].rstrip("/"),
        api_key=values[ENV_API_KEY],
        model=values[ENV_MODEL],
    )


def main() -> int:
    config = load_config()
    print(f"Using model {config.model!r} at {config.base_url}")
    # Implemented in later tasks: request builder (task 3), retry with
    # backoff (task 4), latency/usage reporting (task 5).
    print("Sending the request is not implemented yet", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
