"""Send a chat completion request to an OpenAI-compatible endpoint.

Reads the base URL, API key and model name from environment variables,
retries on 429/5xx with backoff, and prints the latency and token usage.

See docs/requirement document.md for the full requirements.
"""

import os
import sys
from dataclasses import dataclass, field
from typing import Tuple

import requests

DEFAULT_PROMPT = "Say hello in one short sentence."
REQUEST_TIMEOUT = 60  # seconds; keeps the script from hanging forever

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


def build_request(config: Config, prompt: str) -> Tuple[str, dict, dict]:
    """Return the URL, headers and JSON body for a chat completion request."""
    url = f"{config.base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {config.api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "model": config.model,
        "messages": [{"role": "user", "content": prompt}],
    }
    return url, headers, body


def main() -> int:
    config = load_config()
    prompt = " ".join(sys.argv[1:]) or DEFAULT_PROMPT
    url, headers, body = build_request(config, prompt)

    # Single attempt for now; retry with backoff comes in task 4.
    try:
        response = requests.post(url, headers=headers, json=body,
                                 timeout=REQUEST_TIMEOUT)
    except requests.RequestException as exc:
        print(f"Error: request to {url} failed: {exc}", file=sys.stderr)
        return 1
    if not response.ok:
        print(f"Error: HTTP {response.status_code} from {url}: "
              f"{response.text[:500]}", file=sys.stderr)
        return 1

    data = response.json()
    print(f"Reply: {data['choices'][0]['message']['content']}")
    # Latency and token usage reporting comes in task 5.
    return 0


if __name__ == "__main__":
    sys.exit(main())
