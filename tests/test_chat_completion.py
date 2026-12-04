"""Tests for chat_completion.py against a local mock OpenAI-compatible server.

Run from the repository root with:  python -m unittest discover -s tests -v
Uses only the standard library plus `requests`; no real endpoint is needed.
"""

import contextlib
import io
import json
import os
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import chat_completion as cc  # noqa: E402

API_KEY = "sk-test-key"
SUCCESS = {
    "choices": [{"message": {"role": "assistant", "content": "Hello there!"}}],
    "usage": {"prompt_tokens": 12, "completion_tokens": 9, "total_tokens": 21},
}


class MockServer:
    """Serves a scripted list of (status, headers, body, delay) responses.

    The last entry repeats once the list is used up. Every request is recorded.
    """

    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers["Content-Length"])
                server.requests.append({
                    "path": self.path,
                    "headers": dict(self.headers),
                    "body": json.loads(self.rfile.read(length)),
                })
                n = len(server.requests)
                status, headers, body, delay = server.script[min(n, len(server.script)) - 1]
                if delay:
                    time.sleep(delay)
                payload = body if isinstance(body, bytes) else json.dumps(body).encode()
                try:
                    self.send_response(status)
                    for name, value in headers.items():
                        self.send_header(name, value)
                    if "Content-Type" not in headers:
                        self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # client gave up (timeout test)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


def ok(body=SUCCESS, delay=0):
    return (200, {}, body, delay)


def error(status, headers=None):
    return (status, headers or {}, {"error": {"message": f"mock {status}"}}, 0)


def run_main(base_url, args=()):
    """Run cc.main() with the given endpoint; return (exit code, stdout, stderr)."""
    env = {"OPENAI_BASE_URL": base_url, "OPENAI_API_KEY": API_KEY,
           "OPENAI_MODEL": "test-model"}
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.dict(os.environ, env), \
            mock.patch.object(sys, "argv", ["chat_completion.py", *args]), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cc.main()
    return code, out.getvalue(), err.getvalue()


class NoBackoffTestCase(unittest.TestCase):
    """Skips the real backoff waits so the retry tests run fast."""

    def setUp(self):
        patcher = mock.patch.object(cc, "backoff_delay", return_value=0)
        self.backoff = patcher.start()
        self.addCleanup(patcher.stop)


class SuccessPathTests(NoBackoffTestCase):
    def test_prints_reply_latency_and_usage(self):
        with MockServer([ok()]) as srv:
            code, out, _ = run_main(srv.base_url + "/")  # trailing slash is stripped
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], "Reply: Hello there!")
        self.assertRegex(lines[1], r"^Latency: \d+ ms \(attempts: 1\)$")
        self.assertEqual(lines[2], "Tokens: prompt=12, completion=9, total=21")

    def test_request_shape(self):
        with MockServer([ok()]) as srv:
            run_main(srv.base_url, ["What", "is", "2+2?"])
        req = srv.requests[0]
        self.assertEqual(req["path"], "/v1/chat/completions")
        self.assertEqual(req["headers"]["Authorization"], f"Bearer {API_KEY}")
        self.assertEqual(req["headers"]["Content-Type"], "application/json")
        self.assertEqual(req["body"], {
            "model": "test-model",
            "messages": [{"role": "user", "content": "What is 2+2?"}],
        })

    def test_default_prompt(self):
        with MockServer([ok()]) as srv:
            run_main(srv.base_url)
        self.assertEqual(srv.requests[0]["body"]["messages"][0]["content"],
                         cc.DEFAULT_PROMPT)

    def test_missing_usage(self):
        body = {"choices": SUCCESS["choices"]}
        with MockServer([ok(body)]) as srv:
            code, out, _ = run_main(srv.base_url)
        self.assertEqual(code, 0)
        self.assertIn("Tokens: not reported", out)

    def test_non_json_success_is_reported_not_crashed(self):
        """Seen live: an endpoint answering 200 with plain text "OK"."""
        with MockServer([(200, {"Content-Type": "text/plain"}, b"OK", 0)]) as srv:
            code, out, err = run_main(srv.base_url)
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("is not a chat completion", err)
        self.assertEqual(len(srv.requests), 1)  # a bad body is not retried

    def test_json_without_choices_is_reported(self):
        with MockServer([ok({"object": "list", "data": []})]) as srv:
            code, _, err = run_main(srv.base_url)
        self.assertEqual(code, 1)
        self.assertIn("is not a chat completion", err)

    def test_api_key_never_printed(self):
        with MockServer([error(503), ok()]) as srv:
            _, out, err = run_main(srv.base_url)
        self.assertNotIn(API_KEY, out + err)


class RetryTests(NoBackoffTestCase):
    def test_429_then_success(self):
        with MockServer([error(429), ok()]) as srv:
            code, out, err = run_main(srv.base_url)
        self.assertEqual(code, 0)
        self.assertEqual(len(srv.requests), 2)
        self.assertIn("(attempts: 2)", out)
        self.assertIn("Attempt 1 failed (HTTP 429)", err)

    def test_two_503s_then_success(self):
        with MockServer([error(503), error(503), ok()]) as srv:
            code, out, _ = run_main(srv.base_url)
        self.assertEqual(code, 0)
        self.assertEqual(len(srv.requests), 3)
        self.assertIn("(attempts: 3)", out)

    def test_every_5xx_code_is_retried(self):
        for status in (500, 502, 503, 504, 599):
            with self.subTest(status=status), MockServer([error(status), ok()]) as srv:
                code, _, _ = run_main(srv.base_url)
                self.assertEqual(code, 0)
                self.assertEqual(len(srv.requests), 2)

    def test_gives_up_after_three_attempts(self):
        with MockServer([error(500)]) as srv:
            code, _, err = run_main(srv.base_url)
        self.assertEqual(code, 1)
        self.assertEqual(len(srv.requests), 3)
        self.assertEqual(self.backoff.call_count, 2)
        self.assertIn("HTTP 500", err)

    def test_other_4xx_not_retried(self):
        for status in (400, 401, 403, 404, 422):
            with self.subTest(status=status), MockServer([error(status), ok()]) as srv:
                code, _, err = run_main(srv.base_url)
                self.assertEqual(code, 1)
                self.assertEqual(len(srv.requests), 1)
                self.assertIn(f"HTTP {status}", err)

    def test_connection_error_retried_then_fails(self):
        with MockServer([ok()]) as srv:
            dead_url = srv.base_url  # server is shut down when the block ends
        code, _, err = run_main(dead_url)
        self.assertEqual(code, 1)
        self.assertEqual(self.backoff.call_count, 2)
        self.assertEqual(err.count("(ConnectionError)"), 2)
        self.assertIn("failed after 3 attempts", err)

    def test_malformed_url_not_retried(self):
        """A base URL without http(s):// fails at once; report 1 attempt, not 3."""
        code, _, err = run_main("127.0.0.1:1/v1")
        self.assertEqual(code, 1)
        self.assertEqual(self.backoff.call_count, 0)
        self.assertNotIn("Attempt 1 failed", err)
        self.assertIn("failed after 1 attempt:", err)

    def test_timeout_is_retried(self):
        with mock.patch.object(cc, "REQUEST_TIMEOUT", 0.2), \
                MockServer([ok(delay=1)]) as srv:
            code, _, err = run_main(srv.base_url)
        self.assertEqual(code, 1)
        self.assertEqual(len(srv.requests), 3)
        self.assertEqual(err.count("Timeout)"), 2)

    def test_timeout_then_success(self):
        with mock.patch.object(cc, "REQUEST_TIMEOUT", 0.2), \
                MockServer([ok(delay=1), ok()]) as srv:
            code, out, _ = run_main(srv.base_url)
        self.assertEqual(code, 0)
        self.assertIn("(attempts: 2)", out)


class BackoffDelayTests(unittest.TestCase):
    @staticmethod
    def response_with(headers):
        resp = requests.Response()
        resp.headers.update(headers)
        return resp

    def test_exponential_with_jitter(self):
        for attempt, base in ((0, 1.0), (1, 2.0)):
            delay = cc.backoff_delay(attempt, None)
            self.assertGreaterEqual(delay, base)
            self.assertLessEqual(delay, base + 0.25)

    def test_retry_after_seconds_is_used(self):
        self.assertEqual(cc.backoff_delay(0, self.response_with({"Retry-After": "5"})), 5.0)

    def test_retry_after_is_capped(self):
        delay = cc.backoff_delay(0, self.response_with({"Retry-After": "3600"}))
        self.assertEqual(delay, cc.MAX_RETRY_AFTER)

    def test_retry_after_http_date_falls_back_to_backoff(self):
        resp = self.response_with({"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"})
        self.assertLessEqual(cc.backoff_delay(0, resp), 1.25)

    def test_real_waits_between_retries(self):
        """End-to-end with real backoff: two retries should take about 1s + 2s."""
        with MockServer([error(503), error(503), ok()]) as srv:
            start = time.perf_counter()
            code, _, _ = run_main(srv.base_url)
            elapsed = time.perf_counter() - start
        self.assertEqual(code, 0)
        self.assertGreaterEqual(elapsed, 3.0)
        self.assertLess(elapsed, 4.5)


class ConfigTests(unittest.TestCase):
    def test_missing_variables_exit_2(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENAI_")}
        err = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), \
                contextlib.redirect_stderr(err), \
                self.assertRaises(SystemExit) as ctx:
            cc.load_config()
        self.assertEqual(ctx.exception.code, 2)
        for name in ("OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL"):
            self.assertIn(name, err.getvalue())


if __name__ == "__main__":
    unittest.main()
