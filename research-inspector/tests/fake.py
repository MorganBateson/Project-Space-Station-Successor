"""Synthetic test data and a small fake RetroDebugger. No game data in here."""

import base64
import hashlib
import json
import socket
import struct
import threading

GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def module(name, version, payload):
    return name.encode().ljust(16, b"\0") + bytes(version) + struct.pack("<I", 22 + len(payload)) + payload


def snapshot(ram=None, pc=0x1234, vic=None, cpu_version=(1, 4)):
    ram = bytes(ram or bytes(65536))
    vic = bytes(vic or bytes(0x2F))
    cpu = struct.pack("<QBBBBHB", 1000, 1, 2, 3, 0xF0, pc, 0x20)
    chip = b"\0" + vic.ljust(0x40, b"\0") + struct.pack("<III", 11, 0, 99)
    return (b"VICE Snapshot File\x1a" + b"\2\0" + b"C64".ljust(16, b"\0")
            + b"VICE Version\x1a" + bytes(8)
            + module("MAINCPU", cpu_version, cpu)
            + module("C64MEM", (0, 1), b"\x37\x2f\1\1" + ram)
            + module("VIC-II", (1, 3), chip))


def disk(name=b"TEST", body=b"\x00\x28" + bytes(range(256)) * 2, damage=None):
    """A D64 with one PRG whose chain starts at 1/0."""
    data = bytearray(174848)
    chunks = [body[i:i + 254] for i in range(0, len(body), 254)]
    for i, chunk in enumerate(chunks):
        last = i == len(chunks) - 1
        link = bytes([0, len(chunk) + 1]) if last else bytes([1, i + 1])
        data[i * 256:i * 256 + 2 + len(chunk)] = link + chunk
    if damage:
        data[0:2] = bytes(damage)
    entry = bytes([0, 0xFF, 0x82, 1, 0]) + name.ljust(16, b"\xa0") + bytes(9) + bytes([len(chunks), 0])
    offset = (17 * 21 + 1) * 256
    data[offset:offset + 32] = entry
    data[offset + 1] = 0xFF
    return bytes(data)


class FakeServer:
    """Speaks the RetroDebugger framing; ``handlers`` maps fn to (result, binary)."""

    def __init__(self, handlers, accept=True, events=()):
        self.handlers, self.accept, self.events, self.calls = handlers, accept, list(events), []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.sock.close()

    def _read(self, conn, n):
        data = b""
        while len(data) < n:
            part = conn.recv(n - len(data))
            if not part:
                raise ConnectionError
            data += part
        return data

    def _frame(self, conn, payload, opcode=1, final=True):
        n = len(payload)
        size = bytes([n]) if n < 126 else b"\x7e" + struct.pack(">H", n) if n < 65536 else b"\x7f" + struct.pack(">Q", n)
        conn.sendall(bytes([(0x80 if final else 0) | opcode]) + size + payload)

    def _serve(self):
        try:
            with self.sock.accept()[0] as conn:
                self._talk(conn)
        except (OSError, ConnectionError):
            pass

    def _talk(self, conn):
        head = b""
        while b"\r\n\r\n" not in head:
            head += conn.recv(4096)
        key = [l.split(b": ")[1] for l in head.split(b"\r\n") if l.startswith(b"Sec-WebSocket-Key")][0]
        token = base64.b64encode(hashlib.sha1(key + GUID).digest()) if self.accept else b"wrong"
        conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nSec-WebSocket-Accept: " + token + b"\r\n\r\n")
        while True:
            first, second = self._read(conn, 2)
            size = second & 127
            if size > 125:
                size = int.from_bytes(self._read(conn, 2 if size == 126 else 8), "big")
            mask = self._read(conn, 4)
            body = bytes(b ^ mask[i % 4] for i, b in enumerate(self._read(conn, size)))
            if first & 15 == 8:
                return
            if first & 15 == 10:
                continue
            text, _, binary = body.partition(b"\0")
            request = json.loads(text)
            self.calls.append((request["fn"], request["params"], binary))
            for event in self.events:
                self._frame(conn, json.dumps(event).encode())
            self.events = []
            if request["fn"] not in self.handlers:
                reply = {"status": 404, "token": request["token"], "result": {"error": "unknown"}}
                self._frame(conn, json.dumps(reply).encode())
                continue
            handler = self.handlers[request["fn"]]
            if handler is None:
                continue  # never answers
            result, payload = handler(request["params"]) if callable(handler) else handler
            reply = json.dumps({"status": 200, "token": request["token"], "result": result}).encode()
            if payload is not None:
                reply += b"\0" + payload
            self._frame(conn, b"ping", opcode=9)
            half = len(reply) // 2  # exercise fragmented messages
            self._frame(conn, reply[:half], opcode=2, final=False)
            self._frame(conn, reply[half:], opcode=0)
