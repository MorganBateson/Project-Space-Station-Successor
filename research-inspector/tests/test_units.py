import os
import tempfile
import unittest

from pss_inspector import capture, d64, disasm, scenarios, vic, vsf, websocket, workcopy
from pss_inspector.backend import ApiError, ControlNotAllowed, RetroDebugger
from tests import fake


class Transport(unittest.TestCase):
    def test_only_loopback(self):
        for host in ("192.168.1.10", "0.0.0.0", "example.org", "8.8.8.8"):
            with self.assertRaises(websocket.WebSocketError):
                websocket.require_loopback(host)
        self.assertEqual(websocket.require_loopback("::1"), "::1")

    def test_mask_matches_definition(self):
        data, key = bytes(range(11)), b"\1\2\3\4"
        self.assertEqual(websocket.mask(data, key), bytes(b ^ key[i % 4] for i, b in enumerate(data)))

    def test_wrong_accept_header(self):
        with fake.FakeServer({}, accept=False) as server:
            with self.assertRaises(websocket.WebSocketError):
                RetroDebugger(port=server.port, timeout=2)

    def test_binary_reply_ping_fragments_and_event(self):
        ram = bytes(i * 7 & 255 for i in range(65536))
        event = {"event": "breakpoint", "pc": 1}
        with fake.FakeServer({"c64/ram/readBlock": ({}, ram)}, events=[event]) as server:
            with RetroDebugger(port=server.port, timeout=5) as client:
                self.assertEqual(client.ram(), ram)
                self.assertEqual(client.wait_event("breakpoint", 1), event)

    def test_errors_and_timeouts(self):
        with fake.FakeServer({"c64/state": None, "c64/ram/readBlock": ({}, b"short")}) as server:
            with RetroDebugger(port=server.port, timeout=0.3) as client:
                with self.assertRaises(ApiError):
                    client.hello()
                with self.assertRaises(ApiError):
                    client.ram()
                with self.assertRaises(TimeoutError):
                    client.state()

    def test_control_is_refused_before_anything_is_sent(self):
        with fake.FakeServer({}) as server:
            with RetroDebugger(port=server.port, timeout=2) as client:
                for call in (client.pause, lambda: client.write_ram(0, b"\0"), lambda: client.jump(0)):
                    with self.assertRaises(ControlNotAllowed):
                        call()
                client.allow_control = True
                with self.assertRaises(ControlNotAllowed):
                    client.call("c64/snapshot/load", binary=b"x")
            self.assertEqual(server.calls, [])


class Decoders(unittest.TestCase):
    def test_snapshot(self):
        ram = bytearray(65536)
        ram[0xFFFF] = 0xAB
        out = vsf.decode(fake.snapshot(ram, pc=0xC8EB))
        self.assertEqual((out["cpu"]["pc"], out["cpu"]["a"], out["cpu"]["sp"]), (0xC8EB, 1, 0xF0))
        self.assertEqual((out["ram"], out["raster_line"], out["raster_cycle"]), (bytes(ram), 99, 11))

    def test_bad_snapshots(self):
        good = fake.snapshot()
        for bad in (b"", b"x" * 100, good[:-1], fake.snapshot(cpu_version=(9, 9))):
            with self.assertRaises(vsf.SnapshotError):
                vsf.decode(bad)

    def test_vic_state(self):
        regs = bytearray(0x2F)
        regs[0x11], regs[0x16], regs[0x18] = 0x3B, 0x18, 0x38
        regs[0x00], regs[0x10], regs[0x15] = 5, 1, 1
        state = vic.decode(bytes(regs), 0x01)
        self.assertEqual((state["mode"], state["bank"]), ("multicolour bitmap", 0x8000))
        self.assertEqual((state["screen"], state["bitmap"]), (0x8C00, 0xA000))
        self.assertEqual((state["sprites"][0]["x"], state["sprites"][0]["enabled"]), (261, True))

    def test_vic_compare_ignores_only_volatile_bits(self):
        regs = bytearray(0x2F)
        other = bytearray(regs)
        other[0x12], other[0x11], other[0x20] = 77, 0x80, 0xF0
        self.assertEqual(capture.vic_differences(regs, other), [])
        other[0x20] = 1
        self.assertEqual(capture.vic_differences(regs, other), [0x20])

    def test_disassembler(self):
        memory = bytearray(65536)
        memory[0x1000:0x1008] = bytes([0xA9, 0x01, 0x8D, 0x20, 0xD0, 0xD0, 0xF9, 0x60])
        lines = list(disasm.listing(memory, 0x1000, 0x1007))
        self.assertEqual(len(lines), 4)
        for line, text in zip(lines, ("LDA #$01", "STA $D020", "BNE $1000", "RTS")):
            self.assertIn(text, line)


class Files(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def path(self, data, name="t.d64"):
        path = os.path.join(self.folder.name, name)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def test_disk_file(self):
        image = d64.D64(self.path(fake.disk()))
        self.assertEqual(image.directory()[0]["name"], "TEST")
        self.assertEqual(image.program("TEST"), (0x2800, bytes(range(256)) * 2))

    def test_damaged_disk(self):
        with self.assertRaises(d64.DiskError):
            d64.D64(self.path(b"short"))
        for link in ((75, 0), (1, 0)):  # outside the disk, and a loop
            with self.assertRaises(d64.DiskError):
                d64.D64(self.path(fake.disk(damage=link))).program("TEST")

    def test_work_copy_refuses_wrong_application(self):
        with self.assertRaises(workcopy.WorkCopyError):
            workcopy.start(self.folder.name, self.path(fake.disk()), self.folder.name)
        with self.assertRaises(workcopy.WorkCopyError):
            workcopy.stop(self.folder.name)

    def test_export_keeps_earlier_captures(self):
        a = capture.export({}, {"ram.bin": b"1"}, self.folder.name, "../x y")
        b = capture.export({}, {"ram.bin": b"2"}, self.folder.name, "../x y")
        self.assertNotEqual(a, b)
        self.assertEqual(os.path.dirname(a), self.folder.name)


class Scenarios(unittest.TestCase):
    def test_every_scenario_resolves(self):
        table = scenarios.load_all()
        for name in table:
            mission, icon, steps = scenarios.resolve(table, name)
            self.assertTrue(mission.endswith(".MIS") and 0 <= icon <= 7 and steps, name)
            for step in steps:
                self.assertLessEqual(set(step), {"ram", "joystick", "until", "times", "frames"}, name)
                self.assertIn(step.get("joystick", "up"), scenarios.AXES)

    def test_circular_and_unknown(self):
        with self.assertRaises(scenarios.ScenarioError):
            scenarios.resolve({"a": {"from": "a", "steps": []}}, "a")
        with self.assertRaises(scenarios.ScenarioError):
            scenarios.resolve({}, "a")

    def test_restore_writes_state_and_zero_page(self):
        state = bytes(i & 255 for i in range(0x8C4))
        with fake.FakeServer({"c64/ram/writeBlock": ({}, None)}) as server:
            with RetroDebugger(port=server.port, timeout=5, allow_control=True) as client:
                scenarios.restore_mission(client, state)
            writes = {call[1]["address"]: call[2] for call in server.calls}
        self.assertEqual(writes[0x033C], state)
        self.assertEqual(writes[0x3F], state[0x982 - 0x33C:0x9B3 - 0x33C])
        self.assertEqual((writes[0x46], writes[0x63]), (b"\x12", b"\0"))

    def test_tap_holds_until_the_game_saw_it(self):
        polls = [b"\0\0\0", b"\1\0\0"]  # fire is ignored at the first poll
        handlers = {name: ({}, None) for name in (
            "c64/input/joystickDown", "c64/input/joystickUp", "c64/continue",
            "c64/cpu/breakpoint/add", "c64/cpu/breakpoint/remove")}
        handlers["c64/cpu/breakpoint/list"] = ({"breakpoints": []}, None)
        handlers["c64/state"] = ({"isPaused": True, "cpuPC": scenarios.INPUT_DONE}, None)
        handlers["c64/ram/readBlock"] = lambda p: ({}, polls.pop(0))
        with fake.FakeServer(handlers) as server:
            with RetroDebugger(port=server.port, timeout=5, allow_control=True) as client:
                scenarios.tap(client, 16, 2)
            names = [call[0] for call in server.calls]
        self.assertEqual((names[0], names[-1], polls), ("c64/input/joystickDown", "c64/input/joystickUp", []))
        self.assertEqual(names.count("c64/continue"), 2)

    def test_check_reports_differences(self):
        ram = {"c64/ram/readBlock": (lambda p: ({}, b"\x01" * p["size"]))}
        with fake.FakeServer(ram) as server:
            with RetroDebugger(port=server.port, timeout=5) as client:
                self.assertEqual(scenarios.check(client, {"ram": {"$0046": "01"}}), [])
                self.assertEqual(len(scenarios.check(client, {"ram": {"$0046": "02"}})), 1)


if __name__ == "__main__":
    unittest.main()
