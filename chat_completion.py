"""Send a chat completion request to an OpenAI-compatible endpoint.

Reads the base URL, API key and model name from environment variables,
retries on 429/5xx with backoff, and prints the latency and token usage.

See docs/requirement document.md for the full requirements.
"""

import sys


def main() -> int:
    # Implemented in later tasks: config loading (task 2), request builder
    # (task 3), retry with backoff (task 4), latency/usage reporting (task 5).
    print("chat_completion.py: not implemented yet", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
