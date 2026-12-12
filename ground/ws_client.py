"""Minimal RFC 6455 WebSocket client on the standard library.

Enough for the company stream: TLS, the opening handshake, text frames in
both directions, fragmented messages, ping/pong and close. No extensions are
offered, so the server never compresses frames.

    ws = WsClient.connect("wss://host/ws/company/stream?ticket=...&after_seq=0")
    msg = ws.recv(timeout=5.0)     # str, or None if nothing arrived in time
    ws.close()

recv() raises WsClosed when the peer closes or the socket dies. A timeout in
the middle of a frame loses nothing: bytes stay buffered for the next call.
"""
import base64
import hashlib
import os
import socket
import ssl
import struct
from urllib.parse import urlsplit

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
OP_CONT, OP_TEXT, OP_BIN, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA
MAX_MESSAGE_BYTES = 64 * 1024 * 1024      # flight_playback traces are large


class WsError(Exception):
    pass


class WsClosed(WsError):
    def __init__(self, code=None, reason=""):
        WsError.__init__(self, "websocket closed (code=%s %s)" % (code, reason))
        self.code = code
        self.reason = reason


class WsHandshakeError(WsError):
    def __init__(self, status, detail=""):
        WsError.__init__(self, "websocket handshake failed: HTTP %s %s" % (status, detail))
        self.status = status


def _safe_target(url):
    """The URL with its query removed: tickets never reach an error message."""
    parts = urlsplit(url)
    return "%s://%s%s" % (parts.scheme, parts.netloc, parts.path)


class WsClient:
    def __init__(self, sock):
        self._sock = sock
        self._buf = bytearray()
        self._parts = []            # payloads of a fragmented message in progress
        self._parts_op = None
        self._closed = False

    # -- opening handshake ---------------------------------------------------
    @classmethod
    def connect(cls, url, timeout=15.0, user_agent="gryvin-ground/1", headers=None):
        parts = urlsplit(url)
        if parts.scheme not in ("ws", "wss"):
            raise WsError("not a websocket URL: %s" % _safe_target(url))
        host = parts.hostname
        port = parts.port or (443 if parts.scheme == "wss" else 80)
        path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
        try:
            raw = socket.create_connection((host, port), timeout=timeout)
            if parts.scheme == "wss":
                raw = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
        except OSError as err:
            raise WsError("cannot connect to %s: %s" % (_safe_target(url), type(err).__name__))
        key = base64.b64encode(os.urandom(16)).decode()
        default_port = port == (443 if parts.scheme == "wss" else 80)
        lines = ["GET %s HTTP/1.1" % path,
                 "Host: %s" % (host if default_port else "%s:%d" % (host, port)),
                 "Upgrade: websocket", "Connection: Upgrade",
                 "Sec-WebSocket-Key: %s" % key, "Sec-WebSocket-Version: 13",
                 "User-Agent: %s" % user_agent]
        for k, v in (headers or {}).items():
            lines.append("%s: %s" % (k, v))
        ws = cls(raw)
        try:
            raw.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
            head = ws._read_http_head()
        except OSError as err:
            raw.close()
            raise WsError("handshake with %s failed: %s" % (_safe_target(url), type(err).__name__))
        status_line, _, rest = head.partition("\r\n")
        bits = status_line.split(" ", 2)
        status = int(bits[1]) if len(bits) > 1 and bits[1].isdigit() else 0
        if status != 101:
            raw.close()
            raise WsHandshakeError(status, bits[2] if len(bits) > 2 else "")
        hdrs = {}
        for line in rest.split("\r\n"):
            if ":" in line:
                k, v = line.split(":", 1)
                hdrs[k.strip().lower()] = v.strip()
        want = base64.b64encode(hashlib.sha1((key + _GUID).encode()).digest()).decode()
        if hdrs.get("sec-websocket-accept") != want:
            raw.close()
            raise WsHandshakeError(status, "bad Sec-WebSocket-Accept")
        return ws

    def _read_http_head(self):
        while b"\r\n\r\n" not in self._buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise WsHandshakeError(0, "connection closed during handshake")
            self._buf += chunk
            if len(self._buf) > 65536:
                raise WsHandshakeError(0, "oversized handshake response")
        i = self._buf.index(b"\r\n\r\n")
        head = bytes(self._buf[:i]).decode("latin-1")
        del self._buf[:i + 4]          # anything after it is already frame data
        return head

    # -- frames --------------------------------------------------------------
    def _parse_frame(self):
        """Returns (fin, opcode, payload) and consumes it, or None if incomplete."""
        buf = self._buf
        if len(buf) < 2:
            return None
        b0, b1 = buf[0], buf[1]
        masked = bool(b1 & 0x80)
        n = b1 & 0x7F
        pos = 2
        if n == 126:
            if len(buf) < 4:
                return None
            n = struct.unpack(">H", bytes(buf[2:4]))[0]
            pos = 4
        elif n == 127:
            if len(buf) < 10:
                return None
            n = struct.unpack(">Q", bytes(buf[2:10]))[0]
            pos = 10
        if n > MAX_MESSAGE_BYTES:
            raise WsError("frame of %d bytes exceeds the limit" % n)
        mask = None
        if masked:
            if len(buf) < pos + 4:
                return None
            mask = bytes(buf[pos:pos + 4])
            pos += 4
        if len(buf) < pos + n:
            return None
        payload = bytes(buf[pos:pos + n])
        del buf[:pos + n]
        if mask:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        return bool(b0 & 0x80), b0 & 0x0F, payload

    def _send_frame(self, opcode, payload=b""):
        mask = os.urandom(4)
        n = len(payload)
        head = bytearray([0x80 | opcode])
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126)
            head += struct.pack(">H", n)
        else:
            head.append(0x80 | 127)
            head += struct.pack(">Q", n)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._sock.sendall(bytes(head) + mask + body)

    def send_text(self, text):
        self._send_frame(OP_TEXT, text.encode("utf-8"))

    def recv(self, timeout=None):
        """Next complete text message, or None if `timeout` seconds pass first."""
        if self._closed:
            raise WsClosed()
        self._sock.settimeout(timeout)
        while True:
            frame = self._parse_frame()
            if frame is None:
                try:
                    chunk = self._sock.recv(65536)
                except socket.timeout:
                    return None
                except OSError as err:
                    self._drop()
                    raise WsClosed(None, type(err).__name__)
                if not chunk:
                    self._drop()
                    raise WsClosed(None, "connection lost")
                self._buf += chunk
                continue
            fin, op, payload = frame
            if op == OP_PING:
                self._send_frame(OP_PONG, payload)
                continue
            if op == OP_PONG:
                continue
            if op == OP_CLOSE:
                code = struct.unpack(">H", payload[:2])[0] if len(payload) >= 2 else None
                reason = payload[2:].decode("utf-8", "replace")
                try:
                    self._send_frame(OP_CLOSE, payload[:2])
                except OSError:
                    pass
                self._closed = True
                self._sock.close()
                raise WsClosed(code, reason)
            if op in (OP_TEXT, OP_BIN):
                self._parts, self._parts_op = [payload], op
            elif op == OP_CONT:
                if self._parts_op is None:
                    raise WsError("continuation frame with no message in progress")
                self._parts.append(payload)
            else:
                raise WsError("unknown opcode %d" % op)
            if sum(len(p) for p in self._parts) > MAX_MESSAGE_BYTES:
                raise WsError("message exceeds the size limit")
            if fin:
                data = b"".join(self._parts)
                self._parts, self._parts_op = [], None
                return data.decode("utf-8", "replace")

    def _drop(self):
        self._closed = True
        try:
            self._sock.close()
        except OSError:
            pass

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self._send_frame(OP_CLOSE, struct.pack(">H", 1000))
        except OSError:
            pass
        try:
            self._sock.close()
        except OSError:
            pass
