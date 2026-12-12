"""Test doubles for the ground segment: the protocol's own sample packets, a
scriptable in-process WebSocket server, and a fake API client. Stdlib only.
Nothing here touches the network beyond 127.0.0.1.
"""
import base64
import hashlib
import json
import os
import socket
import struct
import sys
import threading

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
for _d in ("ground", "nav", "tools"):
    _p = os.path.join(ROOT, _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


# -- samples straight from the wire-protocol ICD -------------------------------
def protocol_sample(kind):
    """The JSON example for `kind` from docs/docs_protocol.txt, parsed."""
    with open(os.path.join(ROOT, "docs", "docs_protocol.txt"), encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    marks = [i for i, ln in enumerate(lines) if ln.strip() == '"kind": "%s",' % kind]
    for mark in marks:
        for start in range(mark, max(mark - 6, -1), -1):
            if lines[start].strip() != "{":
                continue
            depth = 0
            for end in range(start, len(lines)):
                depth += lines[end].count("{") - lines[end].count("}")
                if depth == 0:
                    text = "\n".join(lines[start:end + 1]).replace("[ ... ]", "[]")
                    try:
                        obj = json.loads(text)
                    except ValueError:
                        break
                    if obj.get("kind") == kind:
                        return obj
                    break
    raise AssertionError("no parseable sample for kind %r in the protocol doc" % kind)


def packet(seq, kind="event", tick=None, **data):
    return {"seq": seq, "tick": 800 + seq if tick is None else tick, "kind": kind, "data": data}


def pulse(seq, tick, cash=1000000.0, clearance="clear", wind=7.0, assemblies=None, lightning=0.02):
    return {"seq": seq, "tick": tick, "kind": "telemetry_pulse", "data": {
        "tick": tick, "cash": cash, "credit_debt": 0.0, "home_spaceport_id": "earth_baja",
        "home_weather": {"spaceport_id": "earth_baja", "wind_shear_ms": wind, "cloud_cover": 0.2,
                         "lightning_risk": lightning, "clearance": clearance,
                         "next_clear_eta_ticks": 0},
        "in_transit_count": 0, "command_queue_len": 0,
        "assemblies": assemblies if assemblies is not None else []}}


def hello(epoch=0, latest=0, min_avail=1, evicted="same", tick=800, company="co-test"):
    # The live server always sets buffer_evicted_before_seq to min_available_seq
    # (the ICD says null unless something was evicted); "same" mirrors the server.
    if evicted == "same":
        evicted = min_avail
    return {"kind": "hello", "company_id": company, "current_tick": tick,
            "home_spaceport_id": "earth_baja", "stream_epoch": epoch, "latest_seq": latest,
            "min_available_seq": min_avail, "retention_window_ticks": 16,
            "buffer_evicted_before_seq": evicted, "buffer_evicted_before_tick": None}


# -- fake API client -------------------------------------------------------------
class FakeApi:
    """Serves GET /v1/company/stream from a list of packets, like the server's ring."""

    def __init__(self, epoch=0, ring=None, tick=800, send_epoch=False):
        self.epoch = epoch
        self.send_epoch = send_epoch      # the live server leaves stream_epoch off this page
        self.ring = list(ring or [])
        self.tick = tick
        self.tickets = 0
        self.stream_calls = []
        self.posted = []
        self.post_error = None
        self.page_limit = None            # force small pages to exercise has_more

    def ws_ticket(self):
        self.tickets += 1
        return "wst-fake-%d" % self.tickets

    def stream_page(self, after_seq, limit=1000):
        self.stream_calls.append(after_seq)
        if self.page_limit:
            limit = min(limit, self.page_limit)
        later = [p for p in self.ring if p["seq"] > after_seq]
        seqs = [p["seq"] for p in self.ring]
        lo = min(seqs) if seqs else None
        page = {"company_id": "co-test", "current_tick": self.tick,
                "retention_window_ticks": 32, "min_available_seq": lo,
                "latest_seq": max(seqs) if seqs else 0, "buffer_evicted_before_seq": lo,
                "buffer_evicted_before_tick": None, "has_more": len(later) > limit,
                "packets": later[:limit]}
        if self.send_epoch:
            page["stream_epoch"] = self.epoch
        return page

    def post_actions(self, actions, idempotency_key):
        if self.post_error is not None:
            raise self.post_error
        dup = any(k == idempotency_key for _, k in self.posted)
        self.posted.append((actions, idempotency_key))
        return {"ok": True, "company_id": "co-test", "queued": 0 if dup else len(actions),
                "deduplicated": dup}

    def whoami(self):
        return {"company_id": "co-test", "tick": self.tick}


class ScriptedWs:
    """Stands in for WsClient: yields the given items from recv().
    A str is a frame, None is a timeout, an Exception instance is raised."""

    def __init__(self, items):
        self.items = list(items)
        self.closed = False

    def recv(self, timeout=None):
        if not self.items:
            from ws_client import WsClosed
            raise WsClosed(1006, "script ended")
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def close(self):
        self.closed = True


def frames(*objs):
    return [json.dumps(o) for o in objs]


# -- a real WebSocket server on localhost ------------------------------------------
class WsConn:
    def __init__(self, sock, path, headers):
        self.sock, self.path, self.headers = sock, path, headers

    def send_raw(self, data):
        self.sock.sendall(data)

    @staticmethod
    def frame(opcode, payload=b"", fin=True):
        head = bytearray([(0x80 if fin else 0) | opcode])
        n = len(payload)
        if n < 126:
            head.append(n)
        elif n < 65536:
            head.append(126)
            head += struct.pack(">H", n)
        else:
            head.append(127)
            head += struct.pack(">Q", n)
        return bytes(head) + payload

    def send_text(self, text, pieces=1):
        raw = text.encode()
        if pieces <= 1:
            return self.send_raw(self.frame(0x1, raw))
        size = max(1, len(raw) // pieces)
        chunks = [raw[i:i + size] for i in range(0, len(raw), size)]
        for i, chunk in enumerate(chunks):
            self.send_raw(self.frame(0x1 if i == 0 else 0x0, chunk, fin=(i == len(chunks) - 1)))

    def _exactly(self, n):
        out = b""
        while len(out) < n:
            chunk = self.sock.recv(n - len(out))
            if not chunk:
                raise ConnectionError("client went away")
            out += chunk
        return out

    def read_frame(self):
        """(opcode, payload, was_masked) of the next client frame."""
        b0, b1 = self._exactly(2)
        n = b1 & 0x7F
        if n == 126:
            n = struct.unpack(">H", self._exactly(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self._exactly(8))[0]
        masked = bool(b1 & 0x80)
        mask = self._exactly(4) if masked else b"\0\0\0\0"
        body = self._exactly(n)
        return b0 & 0x0F, bytes(b ^ mask[i % 4] for i, b in enumerate(body)), masked


class FakeWsServer:
    """Accepts connections on 127.0.0.1 and runs `handler(conn)` for each.
    `status` other than 101 answers the upgrade with that HTTP status instead."""

    def __init__(self, handler, status=101, bad_accept=False):
        self.handler, self.status, self.bad_accept = handler, status, bad_accept
        self.paths = []
        self.errors = []
        self._srv = socket.socket()
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(8)
        self.port = self._srv.getsockname()[1]
        self._alive = True
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    @property
    def url(self):
        return "ws://127.0.0.1:%d" % self.port

    def _serve(self):
        while self._alive:
            try:
                sock, _ = self._srv.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(sock,), daemon=True).start()

    def _one(self, sock):
        try:
            sock.settimeout(5.0)
            head = b""
            while b"\r\n\r\n" not in head:
                chunk = sock.recv(4096)
                if not chunk:
                    return
                head += chunk
            lines = head.decode("latin-1").split("\r\n")
            path = lines[0].split(" ")[1]
            headers = {}
            for ln in lines[1:]:
                if ":" in ln:
                    k, v = ln.split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            self.paths.append(path)
            if self.status != 101:
                sock.sendall(("HTTP/1.1 %d Nope\r\nContent-Length: 0\r\n\r\n" % self.status).encode())
                return
            key = headers.get("sec-websocket-key", "")
            accept = base64.b64encode(hashlib.sha1((key + _GUID).encode()).digest()).decode()
            if self.bad_accept:
                accept = "bm90IHRoZSByaWdodCBrZXk="
            sock.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                          "Connection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n" % accept).encode())
            self.handler(WsConn(sock, path, headers))
        except Exception as err:                 # surfaced by the test through .errors
            self.errors.append(repr(err))
        finally:
            try:
                sock.close()
            except OSError:
                pass

    def stop(self):
        self._alive = False
        try:
            self._srv.close()
        except OSError:
            pass
