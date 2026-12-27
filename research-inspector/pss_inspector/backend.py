"""RetroDebugger backend. Endpoint semantics were read from tag v1.0.2.

Observation is the default. Calls that change emulator state need
``allow_control=True``, so a research session cannot be disturbed by accident.
"""

import json
import os
import time

from . import vsf
from .websocket import WebSocket, WebSocketError

DEFAULT_PORT = 3563

READ_ONLY = frozenset([
    "server/hello", "server/platforms", "server/capabilities", "server/endpoints",
    "server/events", "c64/state", "c64/cpu/status", "c64/cpu/counters/read",
    "c64/cpu/memory/readBlock", "c64/cpu/memory/lastAccess", "c64/ram/readBlock",
    "c64/vic/read", "c64/cia/read", "c64/sid/read", "c64/screen/snapshot",
    "c64/snapshot/save", "c64/cpu/breakpoint/list", "c64/cpu/memory/breakpoint/list",
    "c64/cpu/disassemble", "c64/cpu/codemap", "c64/disk/directory", "c64/warp/get",
    "c64/timeline/status", "c64/input/joystickState",
])


# RetroDebugger 1.0.2 frees the received buffer twice in this endpoint and aborts.
# "c64/snapshot/loadFile" does the same job without the defect.
CRASHES_EMULATOR = frozenset(["c64/snapshot/load"])


class ApiError(Exception):
    def __init__(self, fn, status, detail):
        super().__init__("%s failed with status %s: %s" % (fn, status, detail))
        self.status = status


class ControlNotAllowed(Exception):
    pass


class RetroDebugger:
    def __init__(self, host="127.0.0.1", port=DEFAULT_PORT, timeout=10.0, allow_control=False):
        self.timeout = timeout
        self.allow_control = allow_control
        self.events = []
        self._token = 0
        self._ws = WebSocket(host, port, timeout=timeout)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self._ws.close()

    def call(self, fn, params=None, binary=None):
        """Call an endpoint and return (result dict, binary payload)."""
        if fn in CRASHES_EMULATOR:
            raise ControlNotAllowed("%s crashes RetroDebugger 1.0.2; use load_snapshot" % fn)
        if fn not in READ_ONLY and not self.allow_control:
            raise ControlNotAllowed("%s changes emulator state; use --allow-control on a work copy" % fn)
        self._token += 1
        token = str(self._token)
        message = json.dumps({"fn": fn, "token": token, "params": params or {}}).encode()
        if binary is None:
            self._ws.send(message)
        else:
            self._ws.send(message + b"\0" + binary, opcode=2)
        deadline = time.monotonic() + self.timeout
        while True:
            reply, payload = self._next(deadline, fn)
            if "event" in reply:
                self.events.append(reply)
                continue
            if reply.get("token") != token:
                if "token" not in reply and reply.get("status", 200) >= 400:
                    raise ApiError(fn, reply["status"], reply.get("error"))
                continue  # late reply to a call that timed out earlier
            if reply["status"] >= 300:
                raise ApiError(fn, reply["status"], reply.get("result"))
            return reply.get("result") or {}, payload

    def _next(self, deadline, what):
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("timeout waiting for %s" % what)
        head, _, payload = self._ws.receive(left).partition(b"\0")
        try:
            return json.loads(head), payload
        except ValueError:
            raise WebSocketError("invalid JSON from emulator")

    def wait_event(self, name, timeout):
        """Wait for a broadcast event; returns None when it does not arrive."""
        deadline = time.monotonic() + timeout
        while True:
            for i, event in enumerate(self.events):
                if event["event"] == name:
                    return self.events.pop(i)
            try:
                reply, _ = self._next(deadline, name)
            except TimeoutError:
                return None
            if "event" in reply:
                self.events.append(reply)

    # Observation

    def hello(self):
        return self.call("server/hello")[0]

    def state(self):
        return self.call("c64/state")[0]

    def displayed_cpu(self):
        """CPU status as shown in the RetroDebugger window.

        This is a copy that is refreshed once per rendered UI frame, so it lags
        behind the machine. Use ``registers`` when the exact state matters.
        """
        return self.call("c64/cpu/status")[0]

    def registers(self):
        """CPU registers taken from a coherent snapshot."""
        return vsf.decode(self.snapshot())["cpu"]

    def counters(self):
        return self.call("c64/cpu/counters/read")[0]

    def _block(self, fn, address, size):
        data = self.call(fn, {"address": address, "size": size})[1]
        if len(data) != size:
            raise ApiError(fn, "short read", "%d of %d bytes" % (len(data), size))
        return data

    def ram(self, address=0, size=65536):
        """Physical RAM, independent of the $01 banking."""
        return self._block("c64/ram/readBlock", address, size)

    def cpu_memory(self, address=0, size=65536):
        """Memory as the CPU sees it, including ROM and I/O."""
        return self._block("c64/cpu/memory/readBlock", address, size)

    def _registers(self, fn, count, **extra):
        params = dict(extra, registers=list(range(count)))
        return bytes(r["value"] for r in self.call(fn, params)[0]["registers"])

    def vic(self):
        return self._registers("c64/vic/read", 0x2F)

    def cia(self, num):
        return self._registers("c64/cia/read", 16, num=num)

    def screen_png(self):
        info, png = self.call("c64/screen/snapshot")
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ApiError("c64/screen/snapshot", "bad payload", "not a PNG")
        return info, png

    def snapshot(self):
        """Coherent VICE snapshot taken at one CPU instruction boundary."""
        return self.call("c64/snapshot/save")[1]

    # Control (work copy only)

    def pause(self):
        self.call("c64/pause")
        deadline = time.monotonic() + self.timeout
        while not self.state()["isPaused"]:
            if time.monotonic() > deadline:
                raise TimeoutError("emulator did not pause")
            time.sleep(0.01)

    def resume(self):
        self.call("c64/continue")

    def load_snapshot(self, path):
        """Load a snapshot file; the path is opened by the emulator process."""
        self.call("c64/snapshot/loadFile", {"path": os.path.abspath(path)})

    def write_ram(self, address, data):
        self.call("c64/ram/writeBlock", {"address": address}, bytes(data))

    def jump(self, address):
        if not self.call("c64/cpu/makejmp", {"address": address})[0]["applied"]:
            raise ApiError("c64/cpu/makejmp", "not applied", "$%04X" % address)

    def warp(self, enabled):
        self.call("c64/warp/set", {"warp": enabled})

    def run_frames(self, count):
        return self.call("c64/run/frames", {"count": count})[0]

    def step(self):
        """Step one instruction and wait until the CPU has actually moved."""
        before = self.counters()["cycle"]
        self.call("c64/step/instruction")
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            if self.counters()["cycle"] != before and self.state()["isPaused"]:
                return
        raise TimeoutError("single step did not complete")

    def add_breakpoint(self, address):
        self.call("c64/cpu/breakpoint/add", {"addr": address})

    def remove_breakpoint(self, address):
        self.call("c64/cpu/breakpoint/remove", {"addr": address})

    def key(self, code, down):
        self.call("c64/input/keyDown" if down else "c64/input/keyUp", {"keyCode": code})

    def joystick(self, port, axes, down):
        self.call("c64/input/joystickDown" if down else "c64/input/joystickUp",
                  {"port": port, "axes": axes})
