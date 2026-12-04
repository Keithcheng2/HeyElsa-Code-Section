"""Send a chat completion request to an OpenAI-compatible endpoint.

Reads the base URL, API key and model name from environment variables,
retries on 429/5xx with backoff, and prints the latency and token usage.

See docs/requirement document.md for the full requirements.
"""

import os
import random
import sys
import time
from dataclasses import dataclass, field
from typing import Optional, Tuple

import requests

DEFAULT_PROMPT = "Say hello in one short sentence."
REQUEST_TIMEOUT = 60  # seconds; keeps the script from hanging forever
MAX_RETRIES = 2  # retries after the first attempt, so 3 attempts in total
BACKOFF_BASE = 1.0  # seconds; delays are 1s, then 2s (plus jitter)
MAX_RETRY_AFTER = 30.0  # cap on a server-sent Retry-After, in seconds
RETRY_STATUSES = {429} | set(range(500, 600))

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


class RequestFailed(Exception):
    """A request got no HTTP response; records how many attempts were made."""

    def __init__(self, attempts: int, cause: requests.RequestException):
        super().__init__(str(cause))
        self.attempts = attempts


def backoff_delay(attempt: int, response: Optional[requests.Response]) -> float:
    """Seconds to wait before retry number `attempt` (0-based).

    Uses the server's Retry-After (in seconds) when present, otherwise
    exponential backoff (1s, 2s, ...) with a little random jitter.
    """
    retry_after = response.headers.get("Retry-After") if response is not None else None
    if retry_after and retry_after.strip().isdigit():
        return min(float(retry_after), MAX_RETRY_AFTER)
    return BACKOFF_BASE * 2 ** attempt + random.uniform(0, 0.25)


def post_with_retry(url: str, headers: dict,
                    body: dict) -> Tuple[requests.Response, int, float]:
    """POST, retrying up to MAX_RETRIES times on 429, 5xx and network errors.

    Returns (response, attempts, latency_ms of the last attempt). Other
    statuses are returned at once; after the last attempt the final response
    is returned so the caller can report it. A request that gets no response
    raises RequestFailed: at once if it cannot be retried (e.g. a malformed
    URL), otherwise after the last attempt.
    """
    for attempt in range(MAX_RETRIES + 1):
        response = None
        start = time.perf_counter()
        try:
            response = requests.post(url, headers=headers, json=body,
                                     timeout=REQUEST_TIMEOUT)
            latency_ms = (time.perf_counter() - start) * 1000
            if response.status_code not in RETRY_STATUSES:
                return response, attempt + 1, latency_ms
            reason = f"HTTP {response.status_code}"
        except requests.RequestException as exc:
            retryable = isinstance(exc, (requests.ConnectionError, requests.Timeout))
            if not retryable or attempt == MAX_RETRIES:
                raise RequestFailed(attempt + 1, exc) from exc
            reason = type(exc).__name__
        if attempt == MAX_RETRIES:
            return response, attempt + 1, latency_ms
        delay = backoff_delay(attempt, response)
        print(f"Attempt {attempt + 1} failed ({reason}); "
              f"retrying in {delay:.1f}s", file=sys.stderr)
        time.sleep(delay)
    raise AssertionError("unreachable")


def format_usage(usage: Optional[dict]) -> str:
    """Format the response's token usage, or say it was not reported."""
    if not usage:
        return "Tokens: not reported"
    return ("Tokens: "
            f"prompt={usage.get('prompt_tokens', '?')}, "
            f"completion={usage.get('completion_tokens', '?')}, "
            f"total={usage.get('total_tokens', '?')}")


def main() -> int:
    config = load_config()
    prompt = " ".join(sys.argv[1:]) or DEFAULT_PROMPT
    url, headers, body = build_request(config, prompt)

    try:
        response, attempts, latency_ms = post_with_retry(url, headers, body)
    except RequestFailed as exc:
        plural = "" if exc.attempts == 1 else "s"
        print(f"Error: request to {url} failed after {exc.attempts} "
              f"attempt{plural}: {exc}", file=sys.stderr)
        return 1
    if not response.ok:
        print(f"Error: HTTP {response.status_code} from {url}: "
              f"{response.text[:500]}", file=sys.stderr)
        return 1

    try:
        data = response.json()
        reply = data["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        print(f"Error: HTTP {response.status_code} from {url} is not a chat "
              f"completion (Content-Type: "
              f"{response.headers.get('Content-Type', 'unknown')}): "
              f"{response.text[:500]!r}\nCheck {ENV_BASE_URL} and {ENV_MODEL}.",
              file=sys.stderr)
        return 1
    print(f"Reply: {reply}")
    print(f"Latency: {latency_ms:.0f} ms (attempts: {attempts})")
    print(format_usage(data.get("usage")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
