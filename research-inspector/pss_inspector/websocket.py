"""Minimal RFC 6455 client (standard library only, loopback hosts only)."""

import base64
import hashlib
import ipaddress
import os
import socket
import struct

_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MESSAGE = 32 * 1024 * 1024


class WebSocketError(Exception):
    pass


def require_loopback(host):
    """Refuse anything but a literal loopback address (or 'localhost')."""
    if host == "localhost":
        return "127.0.0.1"
    try:
        if ipaddress.ip_address(host).is_loopback:
            return host
    except ValueError:
        pass
    raise WebSocketError("only loopback addresses are allowed, got %r" % host)


def mask(payload, key):
    if not payload:
        return b""
    n = len(payload)
    stream = (key * (n // 4 + 1))[:n]
    return (int.from_bytes(payload, "big") ^ int.from_bytes(stream, "big")).to_bytes(n, "big")


class WebSocket:
    def __init__(self, host, port, path="/stream", timeout=10.0):
        host = require_loopback(host)
        try:
            self._sock = socket.create_connection((host, port), timeout)
        except OSError as exc:
            raise WebSocketError("cannot connect to %s port %d: %s" % (host, port, exc))
        self._buf = b""
        try:
            self._handshake(host, port, path)
        except Exception:
            self._sock.close()
            raise

    def _handshake(self, host, port, path):
        key = base64.b64encode(os.urandom(16))
        shown = "[%s]" % host if ":" in host else host
        self._send_raw((
            "GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\n"
            "Connection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n" % (path, shown, port, key.decode())
        ).encode())
        while b"\r\n\r\n" not in self._buf:
            if len(self._buf) > 65536:
                raise WebSocketError("oversized handshake response")
            self._fill()
        head, self._buf = self._buf.split(b"\r\n\r\n", 1)
        lines = head.split(b"\r\n")
        if b" 101 " not in lines[0] + b" ":
            raise WebSocketError("handshake refused: %r" % lines[0])
        headers = {}
        for line in lines[1:]:
            name, _, value = line.partition(b":")
            headers[name.strip().lower()] = value.strip()
        expected = base64.b64encode(hashlib.sha1(key + _GUID).digest())
        if headers.get(b"sec-websocket-accept") != expected:
            raise WebSocketError("invalid Sec-WebSocket-Accept")

    def _send_raw(self, data):
        try:
            self._sock.sendall(data)
        except OSError as exc:
            raise WebSocketError("send failed: %s" % exc)

    def _fill(self):
        try:
            data = self._sock.recv(65536)
        except socket.timeout:
            raise TimeoutError("no data from emulator within the timeout")
        except OSError as exc:
            raise WebSocketError("receive failed: %s" % exc)
        if not data:
            raise WebSocketError("connection closed by emulator")
        self._buf += data

    def _take(self, n):
        # A timeout leaves the bytes read so far in the buffer.
        while len(self._buf) < n:
            self._fill()
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _peek_frame(self):
        while len(self._buf) < 2:
            self._fill()
        length, head = self._buf[1] & 0x7F, 2
        if length >= 126:
            size = 2 if length == 126 else 8
            while len(self._buf) < 2 + size:
                self._fill()
            length = int.from_bytes(self._buf[2:2 + size], "big")
            head += size
        if length > MAX_MESSAGE:
            raise WebSocketError("message of %d bytes exceeds the limit" % length)
        if self._buf[1] & 0x80:
            raise WebSocketError("server frame must not be masked")
        return head, length

    def _read_frame(self):
        head, length = self._peek_frame()
        while len(self._buf) < head + length:
            self._fill()
        first = self._buf[0]
        return first, self._take(head + length)[head:]

    def send(self, payload, opcode=1):
        n = len(payload)
        if n < 126:
            head = struct.pack(">BB", 0x80 | opcode, 0x80 | n)
        elif n < 65536:
            head = struct.pack(">BBH", 0x80 | opcode, 0x80 | 126, n)
        else:
            head = struct.pack(">BBQ", 0x80 | opcode, 0x80 | 127, n)
        key = os.urandom(4)
        self._send_raw(head + key + mask(payload, key))

    def receive(self, timeout=None):
        """Return the next complete text or binary message as bytes."""
        if timeout is not None:
            self._sock.settimeout(max(timeout, 0.001))
        parts = b""
        while True:
            first, data = self._read_frame()
            opcode = first & 0x0F
            if opcode == 8:
                raise WebSocketError("emulator closed the WebSocket")
            if opcode == 9:
                self.send(data, opcode=10)
                continue
            if opcode == 10:
                continue
            parts += data
            if first & 0x80:
                return parts

    def close(self):
        try:
            self.send(struct.pack(">H", 1000), opcode=8)
        except WebSocketError:
            pass
        self._sock.close()
