"""ground/api_client.py against a fake game server on 127.0.0.1.

    python3 -I -m unittest discover -s tests -p 'test_api_client.py'

No request leaves this machine: every client here points at a server this
file starts on a loopback port, or at a loopback port with nothing listening.
The injected sleep records the waits, so retry tests take no real time.
"""
import gzip
import json
import os
import socket
import sys
import threading
import traceback
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
_GROUND = os.path.join(ROOT, "ground")
if _GROUND not in sys.path:
    sys.path.insert(0, _GROUND)

import api_client                              # noqa: E402
import config                                  # noqa: E402
from api_client import ApiClient, ApiError     # noqa: E402

# Made up for this file. Distinctive so a leak is easy to search for.
TOKEN = "sr-TESTONLY-zq7Xk2-CANARY-0451-not-a-real-token"

ACTION = {"kind": "spot_trade", "node_id": "earth", "commodity": "lox",
          "delta_tonnes": 1.0}


class FakeServer(object):
    """Answers from a script (a list of response dicts), then 200 {"ok": true}.
    Records every request it receives.

    Response dict keys: status, body (JSON-able, or bytes), headers, gzip,
    drop (read the request, then close the socket without answering),
    echo_auth (put the received Authorization header in the body).
    """

    def __init__(self):
        self.requests = []
        self.script = []
        self._lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                with outer._lock:
                    outer.requests.append({
                        "method": self.command, "path": self.path,
                        "headers": {k.lower(): v for k, v in self.headers.items()},
                        "body": body})
                    spec = outer.script.pop(0) if outer.script else {}
                if spec.get("drop"):
                    self.close_connection = True
                    return
                payload = spec.get("body", {"ok": True})
                if spec.get("echo_auth"):
                    payload = {"error": "unauthorized",
                               "seen": self.headers.get("Authorization")}
                if not isinstance(payload, bytes):
                    payload = json.dumps(payload).encode("utf-8")
                if spec.get("gzip"):
                    payload = gzip.compress(payload)
                self.send_response(spec.get("status", 200))
                self.send_header("Content-Type", "application/json")
                if spec.get("gzip"):
                    self.send_header("Content-Encoding", "gzip")
                for k, v in (spec.get("headers") or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            do_GET = _handle
            do_POST = _handle

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever,
                                        kwargs={"poll_interval": 0.01}, daemon=True)
        self._thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self._thread.join(timeout=5)


def dead_url():
    """A loopback URL with nothing listening: connections are refused."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return "http://127.0.0.1:%d" % port


class ClientCase(unittest.TestCase):
    def setUp(self):
        self.server = FakeServer()
        self.addCleanup(self.server.close)
        self.sleeps = []
        self.client = ApiClient(self.server.url, TOKEN, sleep=self.sleeps.append,
                                timeout=5.0)

    def script(self, *specs):
        self.server.script.extend(specs)

    @property
    def requests(self):
        return self.server.requests


class TestHeadersAndDecoding(ClientCase):
    def test_auth_source_agent_and_gzip_headers_are_sent(self):
        self.client.whoami()
        self.assertEqual(len(self.requests), 1)
        req = self.requests[0]
        self.assertEqual(req["method"], "GET")
        self.assertEqual(req["path"], "/v1/company/whoami")
        h = req["headers"]
        self.assertEqual(h["authorization"], "Bearer " + TOKEN)
        self.assertEqual(h["x-spacerace-source"], "daemon")
        self.assertEqual(h["accept-encoding"], "gzip")
        self.assertEqual(h["user-agent"], config.USER_AGENT)

    def test_source_header_is_configurable(self):
        client = ApiClient(self.server.url, TOKEN, source="custom",
                           sleep=self.sleeps.append)
        client.health()
        self.assertEqual(self.requests[0]["headers"]["x-spacerace-source"], "custom")
        with self.assertRaises(ValueError):
            ApiClient(self.server.url, TOKEN, source="daemon\r\nX-Evil: 1")

    def test_token_is_never_in_the_url(self):
        self.client.stream_page(7, limit=50)
        self.client.events(3)
        for req in self.requests:
            self.assertNotIn(TOKEN, req["path"])
            self.assertNotIn("token", req["path"])

    def test_gzip_response_is_decoded(self):
        big = {"earth_spaceports": [{"id": "earth_baja", "n": i} for i in range(200)]}
        self.script({"body": big, "gzip": True})
        self.assertEqual(self.client.catalog(), big)
        self.assertEqual(self.requests[0]["path"], "/v1/catalog")

    def test_plain_response_is_parsed(self):
        self.script({"body": {"status": "ok", "tick": 12}})
        self.assertEqual(self.client.health(), {"status": "ok", "tick": 12})
        self.assertEqual(self.requests[0]["path"], "/v1/health")

    def test_stream_page_and_events_queries(self):
        self.script({"body": {"packets": [], "has_more": False}},
                    {"body": {"events": []}})
        self.assertEqual(self.client.stream_page(41),
                         {"packets": [], "has_more": False})
        self.client.events(9)
        self.assertEqual(self.requests[0]["path"],
                         "/v1/company/stream?after_seq=41&limit=1000")
        self.assertEqual(self.requests[1]["path"], "/v1/company/events?since_tick=9")

    def test_stream_page_rejects_bad_cursor_without_sending(self):
        for args in ((-1,), (0, 0), (0, 1001), ("5",), (1.5,)):
            with self.assertRaises(ValueError):
                self.client.stream_page(*args)
        self.assertEqual(self.requests, [])

    def test_get_with_params(self):
        self.client.get("/v1/market/orderbook", {"node_id": "earth", "commodity": "lox"})
        self.assertEqual(self.requests[0]["path"],
                         "/v1/market/orderbook?node_id=earth&commodity=lox")

    def test_path_must_be_a_plain_path(self):
        for bad in ("v1/health", "/v1/health?x=1", "http://127.0.0.1/v1/health",
                    "/v1/../admin", "/v1/company/%73tate", "/v1//health", "",
                    "/v1/health\n", "/v1/health\r\nX-Evil: 1", "/v1/health/",
                    "/v1/company/state\n", None):
            with self.assertRaises(ValueError):
                self.client.get(bad)
        self.assertEqual(self.requests, [])


class TestGetRetry(ClientCase):
    def test_503_then_success_uses_the_documented_backoff(self):
        self.script({"status": 503}, {"status": 503}, {"body": {"tick": 5}})
        self.assertEqual(self.client.health(), {"tick": 5})
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(self.sleeps, [0.35, 0.8])

    def test_each_retryable_status_is_retried(self):
        for status in (429, 502, 503, 504):
            del self.requests[:]
            del self.sleeps[:]
            self.script({"status": status}, {"body": {"ok": True}})
            self.assertEqual(self.client.health(), {"ok": True})
            self.assertEqual(len(self.requests), 2, status)
            self.assertEqual(self.sleeps, [0.35], status)

    def test_gives_up_after_max_retries(self):
        self.script(*[{"status": 503, "body": {"error": "unavailable"}}] * 6)
        with self.assertRaises(ApiError) as ctx:
            self.client.whoami()
        err = ctx.exception
        self.assertEqual(err.status, 503)
        self.assertEqual(err.body, {"error": "unavailable"})
        self.assertTrue(err.retryable)
        self.assertEqual(len(self.requests), 4)          # 1 try + 3 retries
        self.assertEqual(self.sleeps, [0.35, 0.8, 1.6])

    def test_max_retries_zero_means_one_attempt(self):
        client = ApiClient(self.server.url, TOKEN, sleep=self.sleeps.append,
                           max_retries=0)
        self.script({"status": 503})
        with self.assertRaises(ApiError):
            client.health()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.sleeps, [])

    def test_400_is_not_retried(self):
        self.script({"status": 400, "body": {"error": "bad_request"}})
        with self.assertRaises(ApiError) as ctx:
            self.client.whoami()
        self.assertEqual(ctx.exception.status, 400)
        self.assertEqual(ctx.exception.body, {"error": "bad_request"})
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.sleeps, [])

    def test_401_403_404_are_not_retried(self):
        for status in (401, 403, 404):
            del self.requests[:]
            self.script({"status": status, "body": {"error": "x"}})
            with self.assertRaises(ApiError) as ctx:
                self.client.whoami()
            self.assertEqual(ctx.exception.status, status)
            self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.sleeps, [])

    def test_retry_after_header_is_honored(self):
        self.script({"status": 429, "headers": {"Retry-After": "1"},
                     "body": {"error": "rate_limited", "retry_after_seconds": 1}},
                    {"body": {"ok": True}})
        self.client.whoami()
        self.assertEqual(self.sleeps, [1.0])

    def test_retry_after_is_capped_at_5_seconds(self):
        self.script({"status": 429, "headers": {"Retry-After": "120"}},
                    {"body": {"ok": True}})
        self.client.whoami()
        self.assertEqual(self.sleeps, [5.0])

    def test_retry_after_never_shortens_the_backoff(self):
        self.script({"status": 429, "headers": {"Retry-After": "0"}},
                    {"status": 429, "headers": {"Retry-After": "soon"}},
                    {"body": {"ok": True}})
        self.client.whoami()
        self.assertEqual(self.sleeps, [0.35, 0.8])

    def test_connection_refused_is_retried_then_raises_status_none(self):
        client = ApiClient(dead_url(), TOKEN, sleep=self.sleeps.append, timeout=2.0)
        with self.assertRaises(ApiError) as ctx:
            client.health()
        self.assertIsNone(ctx.exception.status)
        self.assertTrue(ctx.exception.retryable)
        self.assertEqual(ctx.exception.attempts, 4)
        self.assertEqual(self.sleeps, [0.35, 0.8, 1.6])

    def test_dropped_connection_on_get_is_retried(self):
        self.script({"drop": True}, {"body": {"tick": 1}})
        self.assertEqual(self.client.health(), {"tick": 1})
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(self.sleeps, [0.35])

    def test_redirect_is_not_followed(self):
        # Following it would resend the Authorization header to the new place.
        self.script({"status": 302, "headers": {"Location": self.server.url + "/v1/elsewhere"}})
        with self.assertRaises(ApiError) as ctx:
            self.client.whoami()
        self.assertEqual(ctx.exception.status, 302)
        self.assertEqual(len(self.requests), 1)

    def test_200_that_is_not_json_raises(self):
        self.script({"body": b"<html>captive portal</html>"})
        with self.assertRaises(ApiError) as ctx:
            self.client.whoami()
        self.assertEqual(ctx.exception.status, 200)
        self.assertEqual(len(self.requests), 1)


class TestPostActions(ClientCase):
    def test_body_shape_and_answer(self):
        answer = {"ok": True, "company_id": "co-1", "queued": 2, "deduplicated": False}
        self.script({"body": answer})
        actions = [dict(ACTION), {"kind": "draw_credit", "amount": 5.0}]
        self.assertEqual(self.client.post_actions(actions, "co-1.plan.s1.a1"), answer)
        self.assertEqual(len(self.requests), 1)
        req = self.requests[0]
        self.assertEqual(req["method"], "POST")
        self.assertEqual(req["path"], "/v1/company/actions")
        self.assertEqual(req["headers"]["content-type"], "application/json")
        self.assertEqual(req["headers"]["authorization"], "Bearer " + TOKEN)
        self.assertEqual(json.loads(req["body"].decode("utf-8")),
                         {"actions": actions, "idempotency_key": "co-1.plan.s1.a1"})

    def test_deduplicated_answer_is_returned_as_is(self):
        answer = {"ok": True, "company_id": "co-1", "queued": 0, "deduplicated": True}
        self.script({"body": answer})
        self.assertEqual(self.client.post_actions([dict(ACTION)], "k1"), answer)

    def test_503_is_retried_with_the_same_key_and_body(self):
        self.script({"status": 503}, {"status": 503},
                    {"body": {"ok": True, "queued": 1, "deduplicated": False}})
        out = self.client.post_actions([dict(ACTION)], "co-1.fuel.s2.a1")
        self.assertEqual(out["queued"], 1)
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(self.sleeps, [0.35, 0.8])
        bodies = [json.loads(r["body"].decode("utf-8")) for r in self.requests]
        self.assertEqual([b["idempotency_key"] for b in bodies],
                         ["co-1.fuel.s2.a1"] * 3)
        self.assertEqual(bodies[0], bodies[1])
        self.assertEqual(bodies[1], bodies[2])

    def test_dropped_connection_is_retried_with_the_same_key(self):
        self.script({"drop": True}, {"body": {"ok": True, "queued": 0,
                                              "deduplicated": True}})
        out = self.client.post_actions([dict(ACTION)], "k-drop")
        self.assertTrue(out["deduplicated"])
        keys = [json.loads(r["body"].decode("utf-8"))["idempotency_key"]
                for r in self.requests]
        self.assertEqual(keys, ["k-drop", "k-drop"])

    def test_400_is_not_retried(self):
        self.script({"status": 400, "body": {"error": "unknown field `foo`"}})
        with self.assertRaises(ApiError) as ctx:
            self.client.post_actions([dict(ACTION)], "k1")
        self.assertEqual(ctx.exception.status, 400)
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(len(self.requests), 1)

    def test_missing_key_is_refused_without_sending(self):
        for key in (None, "", "   ", 0, 17, b"k"):
            with self.assertRaises(ValueError):
                self.client.post_actions([dict(ACTION)], key)
        self.assertEqual(self.requests, [])

    def test_key_is_a_required_argument(self):
        with self.assertRaises(TypeError):
            self.client.post_actions([dict(ACTION)])      # pylint: disable=no-value-for-parameter
        self.assertEqual(self.requests, [])

    def test_empty_list_is_refused_without_sending(self):
        with self.assertRaises(ValueError):
            self.client.post_actions([], "k1")
        self.assertEqual(self.requests, [])

    def test_65_actions_are_refused_and_64_are_sent(self):
        with self.assertRaises(ValueError):
            self.client.post_actions([dict(ACTION) for _ in range(65)], "k1")
        self.assertEqual(self.requests, [])
        self.client.post_actions([dict(ACTION) for _ in range(64)], "k1")
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(len(json.loads(self.requests[0]["body"].decode())["actions"]), 64)

    def test_non_list_and_malformed_entries_are_refused_without_sending(self):
        for actions in (None, dict(ACTION), (dict(ACTION),), "spot_trade",
                        [None], ["spot_trade"], [{"node_id": "earth"}]):
            with self.assertRaises(ValueError):
                self.client.post_actions(actions, "k1")
        self.assertEqual(self.requests, [])

    def test_nan_is_refused_before_sending(self):
        with self.assertRaises(ValueError):
            self.client.post_actions(
                [{"kind": "draw_credit", "amount": float("nan")}], "k1")
        self.assertEqual(self.requests, [])


class TestPostOnce(ClientCase):
    STAND = "/v1/company/test-stand/flight"
    BODY = {"blueprint_id": "bp_starter_lifter_mk1", "phase": "ascent",
            "launch_azimuth_deg": 133.63, "script": "def step(telem, mem):\n    return {}\n"}

    def test_200_returns_status_and_body(self):
        self.script({"body": {"outcome": "success"}})
        status, body = self.client.post_once(self.STAND, self.BODY)
        self.assertEqual((status, body), (200, {"outcome": "success"}))
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.requests[0]["path"], self.STAND)
        self.assertEqual(json.loads(self.requests[0]["body"].decode("utf-8")), self.BODY)

    def test_503_makes_exactly_one_request(self):
        self.script({"status": 503, "body": {"error": "hitl_unavailable"}})
        status, body = self.client.post_once(self.STAND, self.BODY)
        self.assertEqual(status, 503)
        self.assertEqual(body, {"error": "hitl_unavailable"})
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.sleeps, [])

    def test_every_retryable_status_still_makes_one_request(self):
        for path in api_client.NEVER_RETRY_PATHS:
            for status in (429, 502, 503, 504):
                del self.requests[:]
                self.script({"status": status})
                got, _ = self.client.post_once(path, {"x": 1})
                self.assertEqual(got, status)
                self.assertEqual(len(self.requests), 1, (path, status))
        self.assertEqual(self.sleeps, [])

    def test_dropped_connection_makes_exactly_one_request(self):
        self.script({"drop": True})
        with self.assertRaises(ApiError) as ctx:
            self.client.post_once(self.STAND, self.BODY)
        self.assertIsNone(ctx.exception.status)
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(len(self.requests), 1)       # the server DID receive it
        self.assertEqual(self.sleeps, [])

    def test_connection_refused_is_not_retried(self):
        client = ApiClient(dead_url(), TOKEN, sleep=self.sleeps.append, timeout=2.0)
        with self.assertRaises(ApiError) as ctx:
            client.post_once("/v1/company/test-stand/autonomy", {"ticks": 1})
        self.assertIsNone(ctx.exception.status)
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(ctx.exception.attempts, 1)
        self.assertEqual(self.sleeps, [])

    def test_internal_retry_flag_cannot_reach_a_never_retry_path(self):
        # Even if some future method asked _request to retry a paid path.
        for path in api_client.NEVER_RETRY_PATHS:
            del self.requests[:]
            self.script({"status": 503})
            with self.assertRaises(ApiError):
                self.client._request("POST", path, body={"x": 1}, retry=True)
            self.assertEqual(len(self.requests), 1, path)
        self.assertEqual(self.sleeps, [])

    def test_actions_without_a_key_cannot_go_through_post_once(self):
        for body in (None, {}, {"actions": [dict(ACTION)]},
                     {"actions": [dict(ACTION)], "idempotency_key": ""}):
            with self.assertRaises(ValueError):
                self.client.post_once("/v1/company/actions", body)
        self.assertEqual(self.requests, [])


class TestMetered(ClientCase):
    def test_methods_raise_without_the_flag_and_send_nothing(self):
        for call in (self.client.telemetry_compact, self.client.state_full):
            with self.assertRaises(ValueError):
                call()
            with self.assertRaises(ValueError):
                call(False)
            with self.assertRaises(ValueError):
                call(1)                      # truthy is not enough
            with self.assertRaises(ValueError):
                call("yes")
        self.assertEqual(self.requests, [])

    def test_generic_get_refuses_the_metered_paths(self):
        for path in ("/v1/company/state", "/v1/company/telemetry",
                     "/V1/Company/State"):
            with self.assertRaises(ValueError):
                self.client.get(path)
            with self.assertRaises(ValueError):
                self.client.get(path, {"compact": 0})
        self.assertEqual(self.requests, [])

    def test_with_the_flag_the_right_paths_are_called(self):
        self.script({"body": {"assemblies": []}}, {"body": {"assemblies": [], "full": 1}})
        self.assertEqual(self.client.telemetry_compact(i_accept_metering=True),
                         {"assemblies": []})
        self.assertEqual(self.client.state_full(i_accept_metering=True),
                         {"assemblies": [], "full": 1})
        self.assertEqual([r["path"] for r in self.requests],
                         ["/v1/company/telemetry", "/v1/company/state"])

    def test_metered_pulls_are_single_attempt(self):
        self.script({"status": 503}, {"drop": True})
        with self.assertRaises(ApiError) as ctx:
            self.client.telemetry_compact(i_accept_metering=True)
        self.assertEqual(ctx.exception.status, 503)
        with self.assertRaises(ApiError) as ctx:
            self.client.state_full(i_accept_metering=True)
        self.assertIsNone(ctx.exception.status)
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(self.sleeps, [])


class TestWsTicket(ClientCase):
    def test_returns_the_ticket_string(self):
        self.script({"body": {"ok": True, "ticket": "wst-abc123",
                              "expires_in_seconds": 60, "scope": "team:co-1"}})
        self.assertEqual(self.client.ws_ticket(), "wst-abc123")
        req = self.requests[0]
        self.assertEqual((req["method"], req["path"]), ("POST", "/v1/company/ws-ticket"))
        self.assertEqual(req["headers"]["authorization"], "Bearer " + TOKEN)
        self.assertEqual(req["body"], b"")

    def test_is_retried_on_503(self):
        self.script({"status": 503}, {"body": {"ok": True, "ticket": "wst-2"}})
        self.assertEqual(self.client.ws_ticket(), "wst-2")
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(self.sleeps, [0.35])

    def test_answer_without_a_ticket_raises(self):
        self.script({"body": {"ok": True}})
        with self.assertRaises(ApiError):
            self.client.ws_ticket()


class TestTokenNeverLeaks(ClientCase):
    def assertClean(self, *texts):
        for text in texts:
            self.assertNotIn(TOKEN, text)
            self.assertNotIn(TOKEN[3:], text)

    def error_texts(self, err):
        return (str(err), repr(err), repr(err.args), repr(err.body),
                repr(vars(err)),
                "".join(traceback.format_exception(type(err), err, err.__traceback__)))

    def test_client_str_repr_and_attributes(self):
        self.assertClean(str(self.client), repr(self.client),
                         repr(vars(self.client)), "%s" % self.client,
                         repr(self.client.__dict__))
        self.assertIn("hidden", repr(self.client))
        self.assertFalse(hasattr(self.client, "token"))

    def test_http_error_that_echoes_the_token_back(self):
        self.script({"status": 401, "echo_auth": True})
        with self.assertRaises(ApiError) as ctx:
            self.client.whoami()
        self.assertEqual(ctx.exception.status, 401)
        self.assertIn("seen", ctx.exception.body)
        self.assertClean(*self.error_texts(ctx.exception))

    def test_plain_text_error_that_echoes_the_token_back(self):
        self.script({"status": 500, "body": ("bad token " + TOKEN).encode("utf-8")})
        with self.assertRaises(ApiError) as ctx:
            self.client.whoami()
        self.assertClean(*self.error_texts(ctx.exception))

    def test_success_body_that_echoes_the_token_back(self):
        self.script({"echo_auth": True})
        self.assertClean(repr(self.client.whoami()))
        self.script({"echo_auth": True, "status": 503})
        self.assertClean(repr(self.client.post_once("/v1/register", {"name": "x"})))

    def test_retry_exhaustion_error(self):
        self.script(*[{"status": 503, "echo_auth": True}] * 4)
        with self.assertRaises(ApiError) as ctx:
            self.client.post_actions([dict(ACTION)], "k1")
        self.assertClean(*self.error_texts(ctx.exception))

    def test_transport_errors(self):
        dead = ApiClient(dead_url(), TOKEN, sleep=self.sleeps.append, timeout=2.0)
        with self.assertRaises(ApiError) as ctx:
            dead.whoami()
        self.assertClean(*self.error_texts(ctx.exception))
        with self.assertRaises(ApiError) as ctx:
            dead.post_once("/v1/company/test-stand/flight", {"x": 1})
        self.assertClean(*self.error_texts(ctx.exception))
        self.script({"drop": True})
        with self.assertRaises(ApiError) as ctx:
            self.client.post_once("/v1/company/test-stand/flight", {"x": 1})
        self.assertClean(*self.error_texts(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)
        self.assertTrue(ctx.exception.__suppress_context__)

    def test_refusals_do_not_mention_the_token(self):
        for call in (lambda: self.client.post_actions([dict(ACTION)], None),
                     lambda: self.client.state_full(),
                     lambda: self.client.get("/v1/company/state"),
                     lambda: self.client.get("no-slash")):
            with self.assertRaises(ValueError) as ctx:
                call()
            self.assertClean(str(ctx.exception), repr(ctx.exception))

    def test_malformed_token_is_rejected_without_echoing_it(self):
        for bad in (TOKEN + "\n", TOKEN + " x", "", None, TOKEN + "\r\nX-Evil: 1"):
            with self.assertRaises(ValueError) as ctx:
                ApiClient(self.server.url, bad)
            self.assertClean(str(ctx.exception), repr(ctx.exception))
        self.assertEqual(self.requests, [])


class TestConstruction(unittest.TestCase):
    def test_only_https_or_loopback_http(self):
        for bad in ("http://example.com", "http://127.0.0.1.example.com",
                    "ftp://127.0.0.1", "example.com", "", None,
                    "https://user:pw@example.com", "https://example.com?x=1"):
            with self.assertRaises(ValueError):
                ApiClient(bad, TOKEN)
        # Constructing makes no request, so these touch no network.
        ApiClient("https://example.invalid", TOKEN)
        ApiClient("https://example.invalid/", TOKEN)
        ApiClient("http://localhost:8080", TOKEN)

    def test_trailing_slash_is_dropped(self):
        self.assertEqual(ApiClient("https://example.invalid/", TOKEN).base_url,
                         "https://example.invalid")

    def test_from_env_uses_config_require_env(self):
        seen = []
        original = config.require_env

        def fake_require_env():
            seen.append(1)
            return "http://127.0.0.1:9", TOKEN

        config.require_env = fake_require_env
        try:
            client = api_client.from_env(source="custom")
        finally:
            config.require_env = original
        self.assertEqual(seen, [1])
        self.assertEqual(client.base_url, "http://127.0.0.1:9")
        self.assertEqual(client.source, "custom")
        self.assertNotIn(TOKEN, repr(client))

    def test_never_retry_and_metered_tables(self):
        self.assertEqual(set(api_client.NEVER_RETRY_PATHS),
                         {"/v1/company/test-stand/flight",
                          "/v1/company/test-stand/autonomy", "/v1/register"})
        self.assertEqual(set(api_client.METERED_PATHS),
                         {"/v1/company/state", "/v1/company/telemetry"})
        self.assertEqual(api_client.BACKOFF_S, (0.35, 0.8, 1.6))
        self.assertEqual(api_client.RETRY_STATUSES, (429, 502, 503, 504))


if __name__ == "__main__":
    unittest.main()
