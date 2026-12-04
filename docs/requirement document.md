# Requirement Document: OpenAI-Compatible Chat Completion Script

## 1. Task Overview

Write a short **Python** script that sends a chat completion request to an **OpenAI-compatible endpoint**.

### Functional requirements

| ID   | Requirement |
|------|-------------|
| FR-1 | Send a single chat completion request (`POST {base_url}/chat/completions`) using the OpenAI request format (`model`, `messages`). |
| FR-2 | Read the **base URL**, **API key** and **model name** from environment variables (proposed names: `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `OPENAI_MODEL`). |
| FR-3 | Fail early with a clear error message if any required environment variable is missing. |
| FR-4 | On HTTP **429** or any **5xx** response, retry **up to two times** (3 attempts total) with backoff between attempts (e.g. exponential: 1s, 2s, optionally with jitter; honour `Retry-After` if present). |
| FR-5 | Do **not** retry other 4xx errors (400, 401, 403, 404, …); report them and exit non-zero. |
| FR-6 | Print the **latency** of the request (wall-clock time, in milliseconds or seconds). |
| FR-7 | Print the **token usage** from the response's `usage` object: `prompt_tokens`, `completion_tokens`, `total_tokens`. |
| FR-8 | Print the model's reply text (`choices[0].message.content`) so the result can be checked. |

### Non-functional requirements

| ID    | Requirement |
|-------|-------------|
| NFR-1 | Language: **Python 3.9+**. |
| NFR-2 | Keep it **short and readable**: a single file, ideally under ~100 lines. |
| NFR-3 | Minimal dependencies: the `requests` library, or only the standard library (`urllib`). Do not use the `openai` SDK, so the retry logic is visible and written by hand. |
| NFR-4 | Never print or log the API key. |
| NFR-5 | Set a request timeout so the script cannot hang forever. |
| NFR-6 | Exit code `0` on success, non-zero on failure. |

### Deliverable

- `chat_completion.py` in the repository root (or `src/`).
- A short `README.md` section showing how to set the environment variables and run the script.

---

## 2. Using the script with Infero

Infero is HeyElsa's inference gateway for open models such as DeepSeek, Qwen,
Kimi and GLM. It exposes an OpenAI-compatible API, so this script works with it
without code changes; only the environment variables change:

| Variable          | Value                          |
|-------------------|--------------------------------|
| `OPENAI_BASE_URL` | `https://api.infero.xyz/v1`    |
| `OPENAI_API_KEY`  | an Infero key (`sk-infero-...`) |
| `OPENAI_MODEL`    | e.g. `deepseek-v4-flash`       |

The script sends the key as `Authorization: Bearer <key>`, which is the scheme
Infero expects. Retries on 429/5xx still apply, and they complement Infero's own
failover between upstream providers rather than replacing it.

"Inference" here means running a trained model: sending a prompt to a hosted
model and getting the completion back. The model itself is not trained or changed.

---

## 3. Approach

1. **Configuration from the environment**
   Read `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `OPENAI_MODEL` with `os.environ`. Strip a trailing `/` from the base URL. Exit with a helpful message if any is missing.

2. **Build the request**
   - URL: `f"{base_url}/chat/completions"`
   - Headers: `Authorization: Bearer <key>`, `Content-Type: application/json`
   - Body: `{"model": model, "messages": [{"role": "user", "content": prompt}]}`
   - Prompt: a fixed default, optionally overridden by a command-line argument.

3. **Send with retries**
   - Loop for at most 3 attempts (1 initial + 2 retries).
   - Retry when the status is `429` or `500–599`, and on connection errors / timeouts.
   - Backoff: `delay = base * 2 ** attempt` (e.g. 1s then 2s), plus a little random jitter; if the server sends `Retry-After`, use that value instead.
   - Any other non-2xx status: stop immediately and report the error body.

4. **Measure latency**
   Use `time.perf_counter()` around the request. Report the latency of the successful attempt, and optionally the total time including retries and the number of attempts.

5. **Print results**
   Parse the JSON, print the reply text, the latency, and `prompt_tokens` / `completion_tokens` / `total_tokens` from `usage` (print "not reported" if the endpoint omits `usage`).

6. **Test it**
   - Run against a real endpoint (OpenAI or a local server such as Ollama).
   - Simulate failures to check retries, e.g. a wrong base URL for connection errors, or a tiny local mock server that returns 429/503 once and then 200.

### Expected output (example)

```
Reply: Hello! How can I help you today?
Latency: 842 ms (attempts: 1)
Tokens: prompt=12, completion=9, total=21
```

---

## 4. Task Breakdown

| # | Sub-task | Description | Done when |
|---|----------|-------------|-----------|
| 1 | Project setup | Create `chat_completion.py`, `requirements.txt` (`requests`) and `.gitignore` (ignore `.env`, `__pycache__`, virtualenvs). | Files exist; `pip install -r requirements.txt` works. |
| 2 | Config loading | Function `load_config()` that reads and checks the three environment variables. | Missing variable gives a clear message and non-zero exit. |
| 3 | Request builder | Build URL, headers and JSON body for `/chat/completions`. | A single request succeeds against a real endpoint. |
| 4 | Retry with backoff | Function `post_with_retry()` handling 429/5xx/connection errors with at most 2 retries and exponential backoff (respecting `Retry-After`). | Mock 429/503 responses are retried; 401/400 are not; gives up after 3 attempts. |
| 5 | Latency and usage reporting | Time the call with `perf_counter`; print reply, latency and token usage. | Output matches the expected format above. |
| 6 | Testing | Manual run against a real endpoint; mock-server test for the retry path. | Success path and retry path both checked. |
| 7 | Documentation and hand-off | README usage section; paste code in reply or publish as a GitHub gist. | Reviewer can run the script by following the README. |

### Suggested order

1 → 2 → 3 → 5 → 4 → 6 → 7
(Get a working happy path first, then add retries, then test and document.)

---

## 5. Out of Scope

- Streaming responses (`stream: true`).
- Multi-turn conversations, tool/function calling.
- Async or concurrent requests.
- Packaging the script as an installable library.
