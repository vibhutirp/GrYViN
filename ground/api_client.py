"""HTTP client for the Space Race company plane. Stdlib only.

What it enforces (PROTOCOL_ICD sections 1-3 and 6, CLAUDE.md hard rules 4-5):

  * Retried with backoff 0.35 s -> 0.8 s -> 1.6 s on 429/502/503/504 and on
    transport errors: GETs, POST /v1/company/ws-ticket, and
    POST /v1/company/actions (which is only ever sent WITH an
    idempotency_key, and every retry carries the same key).
  * Never retried: anything sent with post_once() - the paid test stands and
    /v1/register. A transport error after the server received the request
    could charge twice.
  * The two metered snapshot GETs need i_accept_metering=True, are not
    reachable through get(), and are sent once, without retry.
  * HTTP 200 from post_actions() means queued, not executed. The outcome is
    the action_receipt packet on the stream.
  * The team token is held in a closure, not in an attribute. It is never
    put in a URL, an exception, repr() or any text this module produces, and
    it is cut out of response bodies before they are parsed. Redirects are
    not followed, so the Authorization header cannot be sent to another host.
"""
import gzip
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import config  # noqa: E402

ACTIONS_PATH = "/v1/company/actions"
WS_TICKET_PATH = "/v1/company/ws-ticket"
METERED_PATHS = ("/v1/company/state", "/v1/company/telemetry")
NEVER_RETRY_PATHS = ("/v1/company/test-stand/flight",
                     "/v1/company/test-stand/autonomy", "/v1/register")
RETRY_STATUSES = (429, 502, 503, 504)
BACKOFF_S = (0.35, 0.8, 1.6)
RETRY_AFTER_CAP_S = 5.0
MAX_ACTIONS_PER_POST = 64
SOURCES = ("custom", "daemon", "mcp")
_LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")
_PATH_OK = re.compile(r"(/[A-Za-z0-9._~-]+)+")     # used with fullmatch
_HIDDEN = "<token hidden>"


class ApiError(Exception):
    """A request that did not end in a 2xx JSON answer.

    status     HTTP status, or None when no HTTP answer arrived (transport).
    body       parsed JSON if the body was JSON, else text, else None.
    retryable  True when the failure is transient (429/502/503/504 or a
               transport error) AND repeating this request is safe. Always
               False for post_once() and the metered GETs.
    """

    def __init__(self, message, status=None, body=None, retryable=False,
                 method=None, path=None, attempts=1):
        Exception.__init__(self, message)
        self.status = status
        self.body = body
        self.retryable = retryable
        self.method = method
        self.path = path
        self.attempts = attempts


class _Transport(Exception):
    """No HTTP answer: refused, reset, timed out, closed early."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None       # the 3xx then surfaces as an HTTPError


def _describe(err):
    reason = getattr(err, "reason", None)
    if isinstance(reason, BaseException):
        return "%s: %s" % (type(reason).__name__, reason)
    return "%s: %s" % (type(err).__name__, reason if reason is not None else err)


def _retry_after_s(headers, parsed):
    raw = headers.get("Retry-After") if headers is not None else None
    if raw is None and isinstance(parsed, dict):
        raw = parsed.get("retry_after_seconds")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value != value or value < 0:
        return None
    return value


def _clean_path(path):
    if not isinstance(path, str) or not _PATH_OK.fullmatch(path) or "/." in path:
        raise ValueError("path must look like /v1/..., with query values passed "
                         "in params")
    return path


class ApiClient(object):

    def __init__(self, base_url, token, source="daemon", timeout=20.0,
                 sleep=time.sleep, max_retries=3):
        if not isinstance(base_url, str):
            raise ValueError("base_url must be a string")
        parts = urllib.parse.urlsplit(base_url)
        loopback = parts.hostname in _LOOPBACK_HOSTS
        if not (parts.scheme == "https" or (parts.scheme == "http" and loopback)):
            raise ValueError("base_url must be https:// (or http:// on a loopback "
                             "test server)")
        if not parts.hostname or parts.username or parts.password or parts.query \
                or parts.fragment:
            raise ValueError("base_url must be scheme://host[:port][/prefix] only")
        # http.client quotes a bad header value in its error; check here so a
        # malformed token can never be echoed.
        if not isinstance(token, str) or not re.fullmatch(r"[\x21-\x7e]+", token):
            raise ValueError("token must be a non-empty string without spaces or "
                             "control characters")
        if source not in SOURCES:
            raise ValueError("source must be one of %s" % ", ".join(SOURCES))
        if isinstance(max_retries, bool) or not isinstance(max_retries, int) \
                or max_retries < 0:
            raise ValueError("max_retries must be an integer >= 0")
        self.base_url = base_url.rstrip("/")
        self.source = source
        self.timeout = float(timeout)
        self.max_retries = max_retries
        self._sleep = sleep

        def auth_header():
            return "Bearer " + token

        def scrub(text):
            return text.replace(token, _HIDDEN)

        self._auth_header = auth_header
        self._scrub = scrub
        handlers = [_NoRedirect()]
        if loopback:
            handlers.append(urllib.request.ProxyHandler({}))   # never proxy loopback
        self._opener = urllib.request.build_opener(*handlers)

    def __repr__(self):
        return "ApiClient(base_url=%r, source=%r, token=%s)" % (
            self.base_url, self.source, _HIDDEN)

    __str__ = __repr__

    # ------------------------------------------------------------ transport

    def _send(self, method, path, params, body, timeout):
        """One HTTP exchange. Returns (status, headers, parsed body); raises
        _Transport when no complete HTTP answer arrived."""
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        # allow_nan=False: NaN / Infinity are not JSON; fail here, before sending.
        data = None if body is None else json.dumps(body, allow_nan=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", self._auth_header())
        req.add_header("Accept", "application/json")
        req.add_header("Accept-Encoding", "gzip")
        req.add_header("User-Agent", config.USER_AGENT)
        req.add_header("X-Spacerace-Source", self.source)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            try:
                resp = self._opener.open(req, timeout=timeout)
            except urllib.error.HTTPError as err:
                resp = err
            try:
                status = resp.getcode()
                headers = resp.headers
                raw = resp.read()
            finally:
                resp.close()
        except (urllib.error.URLError, http.client.HTTPException, OSError) as err:
            message = self._scrub(_describe(err))
            raise _Transport(message) from None
        encoding = (headers.get("Content-Encoding") or "").strip().lower()
        if encoding == "gzip":
            try:
                raw = gzip.decompress(raw)
            except (OSError, EOFError, zlib.error):
                return status, headers, "<undecodable gzip body>"
        text = self._scrub(raw.decode("utf-8", errors="replace"))
        if not text.strip():
            return status, headers, None
        try:
            return status, headers, json.loads(text)
        except ValueError:
            return status, headers, text

    def _backoff_s(self, attempt, headers, parsed):
        base = BACKOFF_S[min(attempt - 1, len(BACKOFF_S) - 1)]
        asked = _retry_after_s(headers, parsed)
        if asked is None:
            return base
        return min(max(base, asked), RETRY_AFTER_CAP_S)

    def _request(self, method, path, params=None, body=None, retry=False,
                 timeout=None):
        """Returns the parsed body of a 2xx answer, else raises ApiError."""
        path = _clean_path(path)
        if path.lower() in NEVER_RETRY_PATHS:
            retry = False
        allowed = 1 + (self.max_retries if retry else 0)
        timeout = self.timeout if timeout is None else timeout
        attempt = 0
        while True:
            attempt += 1
            try:
                status, headers, parsed = self._send(method, path, params, body, timeout)
            except _Transport as err:
                if attempt < allowed:
                    self._sleep(self._backoff_s(attempt, None, None))
                    continue
                raise ApiError(
                    "%s %s: no HTTP answer after %d attempt(s) (%s)"
                    % (method, path, attempt, err),
                    status=None, body=None, retryable=retry, method=method,
                    path=path, attempts=attempt) from None
            if 200 <= status < 300:
                return parsed
            transient = status in RETRY_STATUSES
            if transient and attempt < allowed:
                self._sleep(self._backoff_s(attempt, headers, parsed))
                continue
            summary = json.dumps(parsed) if not isinstance(parsed, str) else parsed
            raise ApiError(
                "%s %s: HTTP %d after %d attempt(s): %s"
                % (method, path, status, attempt, summary[:300]),
                status=status, body=parsed, retryable=bool(retry and transient),
                method=method, path=path, attempts=attempt)

    def _expect_dict(self, method, path, parsed):
        if not isinstance(parsed, dict):
            raise ApiError("%s %s: HTTP 2xx but the body is not a JSON object"
                           % (method, path), status=200, body=parsed,
                           retryable=False, method=method, path=path)
        return parsed

    # ----------------------------------------------------------------- GETs

    def get(self, path, params=None):
        """GET with retry. Returns the parsed JSON. The metered snapshot
        endpoints are refused here: use telemetry_compact() / state_full()."""
        path = _clean_path(path)
        if path.lower().rstrip("/") in METERED_PATHS:
            raise ValueError("%s is metered (excess pulls cost thousands); use "
                             "telemetry_compact() or state_full() with "
                             "i_accept_metering=True" % path)
        parsed = self._request("GET", path, params=params, retry=True)
        if isinstance(parsed, str) or parsed is None:
            raise ApiError("GET %s: HTTP 2xx but the body is not JSON" % path,
                           status=200, body=parsed, retryable=False,
                           method="GET", path=path)
        return parsed

    def whoami(self):
        return self.get("/v1/company/whoami")

    def health(self):
        return self.get("/v1/health")

    def catalog(self):
        return self.get("/v1/catalog")

    def stream_page(self, after_seq, limit=1000):
        """One page of the HTTP gap-recovery cursor. Loop while has_more."""
        for name, value in (("after_seq", after_seq), ("limit", limit)):
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError("%s must be an integer" % name)
        if after_seq < 0:
            raise ValueError("after_seq must be >= 0")
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be 1..1000")
        path = "/v1/company/stream"
        return self._expect_dict("GET", path, self.get(
            path, [("after_seq", after_seq), ("limit", limit)]))

    def events(self, since_tick):
        if isinstance(since_tick, bool) or not isinstance(since_tick, int) \
                or since_tick < 0:
            raise ValueError("since_tick must be an integer >= 0")
        return self.get("/v1/company/events", [("since_tick", since_tick)])

    # ---------------------------------------------------------- metered GETs

    def _metered(self, path, i_accept_metering):
        if i_accept_metering is not True:
            raise ValueError("GET %s is metered: the free quota is tiny and an "
                             "excess pull costs $150 to $25,000. Pass "
                             "i_accept_metering=True for a cold recovery only."
                             % path)
        # One attempt: a retry after a lost answer would spend a second pull.
        parsed = self._request("GET", path, retry=False)
        return self._expect_dict("GET", path, parsed)

    def telemetry_compact(self, i_accept_metering=False):
        """Compact cold-recovery snapshot. Free quota: 2 per 16 ticks."""
        return self._metered("/v1/company/telemetry", i_accept_metering)

    def state_full(self, i_accept_metering=False):
        """Full cold-recovery snapshot. Free quota: 1 per 32 ticks."""
        return self._metered("/v1/company/state", i_accept_metering)

    # ---------------------------------------------------------------- POSTs

    def ws_ticket(self):
        """Mints a 60 s single-use WebSocket ticket; returns the "wst-..."
        string. The ticket is a credential too: do not log it."""
        parsed = self._request("POST", WS_TICKET_PATH, retry=True)
        ticket = parsed.get("ticket") if isinstance(parsed, dict) else None
        if not isinstance(ticket, str) or not ticket:
            raise ApiError("POST %s: HTTP 2xx but no ticket in the answer"
                           % WS_TICKET_PATH, status=200, body=None,
                           retryable=False, method="POST", path=WS_TICKET_PATH)
        return ticket

    def post_actions(self, actions, idempotency_key):
        """Enqueue 1..64 actions under one idempotency key. Returns the
        server's dict: {"ok", "company_id", "queued", "deduplicated"}.
        200 means queued; wait for the action_receipt packets.

        Refuses (ValueError, nothing sent): a missing or empty key, a
        non-list, an empty list, more than 64 actions, an entry that is not
        a dict with a "kind". Retries reuse the same key, so the server
        deduplicates a batch it already took.
        """
        if not isinstance(idempotency_key, str) or not idempotency_key.strip():
            raise ValueError("post_actions needs a non-empty idempotency_key; "
                             "actions are never sent without one")
        if not isinstance(actions, list):
            raise ValueError("actions must be a list of action dicts")
        if not actions:
            raise ValueError("actions is empty; the server takes 1..64")
        if len(actions) > MAX_ACTIONS_PER_POST:
            raise ValueError("%d actions in one POST; the cap is %d"
                             % (len(actions), MAX_ACTIONS_PER_POST))
        for i, action in enumerate(actions):
            if not isinstance(action, dict) or not isinstance(action.get("kind"), str):
                raise ValueError("actions[%d] is not a dict with a 'kind'" % i)
        body = {"actions": actions, "idempotency_key": idempotency_key}
        parsed = self._request("POST", ACTIONS_PATH, body=body, retry=True)
        return self._expect_dict("POST", ACTIONS_PATH, parsed)

    def post_once(self, path, body, timeout=None):
        """Exactly one POST, never retried. Returns (status, parsed body) for
        ANY HTTP status, so a 400/402/429/503 from a test stand can be read
        and saved. Raises ApiError (status None) when no HTTP answer arrived:
        the server may still have received the request, so do NOT send it
        again before checking cash with whoami().

        For the test stands pass a long timeout (the stand runs the whole
        flight before answering), e.g. timeout=180.
        """
        path = _clean_path(path)
        if body is not None and not isinstance(body, dict):
            raise ValueError("body must be a dict or None")
        if path.lower() == ACTIONS_PATH:
            key = body.get("idempotency_key") if body else None
            if not isinstance(key, str) or not key.strip():
                raise ValueError("actions are never sent without an "
                                 "idempotency_key; use post_actions()")
        timeout = self.timeout if timeout is None else timeout
        try:
            status, _headers, parsed = self._send("POST", path, None, body, timeout)
        except _Transport as err:
            raise ApiError(
                "POST %s: no HTTP answer (%s). Sent once and NOT retried; the "
                "server may have received it. Check cash before sending again."
                % (path, err), status=None, body=None, retryable=False,
                method="POST", path=path, attempts=1) from None
        return status, parsed


def from_env(source="daemon"):
    """Client for the server and token in the environment / .env."""
    url, token = config.require_env()
    return ApiClient(url, token, source=source)
