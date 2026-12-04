# OpenAI-Compatible Chat Completion Script

A short Python script that sends one chat completion request to any
OpenAI-compatible endpoint, retries on rate limits and server errors, and
prints the reply, the latency and the token usage.

```
Reply: Hello, it is nice to meet you.
Latency: 524 ms (attempts: 1)
Tokens: prompt=8, completion=9, total=17
```

Requirements and design notes: [docs/requirement document.md](docs/requirement%20document.md).

## Requirements

- Python 3.9 or newer
- [`requests`](https://pypi.org/project/requests/) (installed from `requirements.txt`)

## Setup

Create a virtual environment and install the dependency. A virtual environment
is needed on systems that block system-wide `pip` installs (for example Arch,
Debian, Ubuntu, Fedora: "externally-managed-environment").

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Leave the environment later with `deactivate`; re-enter it with
`source .venv/bin/activate`.

## Configuration

The script reads three environment variables. All are required.

| Variable          | Meaning                                   | Example                     |
|-------------------|-------------------------------------------|-----------------------------|
| `OPENAI_BASE_URL` | Base URL of the API, up to and including the version path (a trailing `/` is fine) | `https://api.openai.com/v1` |
| `OPENAI_API_KEY`  | API key, sent as `Authorization: Bearer <key>` | `sk-...`             |
| `OPENAI_MODEL`    | Model name                                | `gpt-4o-mini`               |

Set the key at a hidden prompt so it does not appear on screen or in your
shell history (paste the key, then press Enter):

```bash
read -rs OPENAI_API_KEY && export OPENAI_API_KEY
```

Then set the other two, for example:

```bash
export OPENAI_BASE_URL=https://api.openai.com/v1 OPENAI_MODEL=gpt-4o-mini
```

### Provider examples

Any service that implements `POST /chat/completions` in the OpenAI format works.

| Provider      | `OPENAI_BASE_URL`                                          | `OPENAI_MODEL` (example)  |
|---------------|------------------------------------------------------------|---------------------------|
| OpenAI        | `https://api.openai.com/v1`                                | `gpt-4o-mini`             |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta/openai`  | `gemini-3.1-flash-lite`   |
| Groq          | `https://api.groq.com/openai/v1`                           | `llama-3.1-8b-instant`    |
| Infero        | `https://api.infero.xyz/v1`                                | `deepseek-v4-flash`       |
| Ollama (local)| `http://localhost:11434/v1`                                | `llama3.2` (any non-empty key, e.g. `ollama`) |

Model names change over time; check the provider's model list. For Gemini,
drop the `models/` prefix that its model list shows.

## Usage

```bash
python chat_completion.py                     # default prompt
python chat_completion.py What is 2 + 2?      # custom prompt
```

Retries and errors are printed to stderr; the reply, latency and token usage
to stdout.

## Behaviour

- **Retries:** on HTTP `429`, any `5xx`, connection errors and timeouts, the
  script retries up to **2 times** (3 attempts in total). Other errors such as
  `400`, `401`, `403` and `404` are reported straight away without retrying.
- **Backoff:** waits about 1 s, then 2 s (plus up to 0.25 s of random jitter).
  If the server sends `Retry-After` in seconds, that value is used instead,
  capped at 30 s.
- **Timeout:** each attempt gives up after 60 seconds.
- **Latency:** wall-clock time of the final attempt in milliseconds, measured
  with `time.perf_counter()`. Waits between retries are not included.
  `attempts` shows how many tries it took.
- **Token usage:** `prompt_tokens`, `completion_tokens` and `total_tokens` from
  the response's `usage` object; `Tokens: not reported` if the endpoint omits it.
- **Security:** the API key is never printed.

Example of a failing endpoint:

```
Attempt 1 failed (HTTP 503); retrying in 1.1s
Attempt 2 failed (HTTP 503); retrying in 2.2s
Error: HTTP 503 from https://.../chat/completions: {...}
```

### Exit codes

| Code | Meaning |
|------|---------|
| `0`  | Success |
| `1`  | Request failed (HTTP error, network error, or a response that is not a chat completion) |
| `2`  | A required environment variable is missing |

## Tests

The tests start a local mock server, so they need no API key or network
access. They cover the success path, request format, retries on 429/5xx and
timeouts, no retries on other 4xx, backoff timing, `Retry-After` handling and
missing configuration.

```bash
python -m unittest discover -s tests -v
```

## Project layout

```
chat_completion.py            the script
requirements.txt              dependency (requests)
tests/test_chat_completion.py tests against a local mock server
docs/requirement document.md  requirements and task breakdown
```
