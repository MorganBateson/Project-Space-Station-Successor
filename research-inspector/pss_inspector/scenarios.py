"""Reproducible research scenarios for Project: Space Station.

A scenario starts from one snapshot of the booted game, restores a mission file
the way the game's own resume routine does ($3EC4 in DMAN), and enters a screen
through the game's own icon dispatcher ($C91F). Everything happens in the RAM of
the work copy. The emulator advances in whole frames, so runs can be repeated.
"""

import json
import os
import time

from . import capture, d64, trace

STATE_START, STATE_END = 0x033C, 0x0BFF
# (address in the mission file, live address, size), from DMAN $3EC4-$3EF8
RESTORE = [(0x0980, 0x002A, 2), (0x0982, 0x003F, 0x31), (0x09B3, 0x0228, 0x24), (0x09D7, 0x0293, 12)]
AXES = {"up": 1, "down": 2, "left": 4, "right": 8, "fire": 16}
JOYSTICK_PORT = 1  # API index of C64 control port 2
IDLE_LOOP = range(0xCAB8, 0xCAC3)
STUB = 0x0110  # unused bottom of the stack page
DISPATCH = 0xC91F
INPUT_DONE = 0xCAFF  # end of the joystick routine $CACF; results in $08, $09 and $0A


class ScenarioError(Exception):
    pass


def load_all():
    with open(os.path.join(os.path.dirname(__file__), "scenarios.json")) as handle:
        return json.load(handle)


def number(text):
    return int(text.replace("$", "0x"), 0)


def resolve(table, name):
    """Return (mission, icon, steps) with the steps of all parents first."""
    steps, seen = [], set()
    while True:
        if name not in table or name in seen:
            raise ScenarioError("unknown or circular scenario %r" % name)
        seen.add(name)
        entry = table[name]
        steps = entry["steps"] + steps
        if "from" not in entry:
            return entry["mission"], entry["icon"], steps
        name = entry["from"]


def frames(client, count):
    while count > 0:
        part = min(count, 100)
        if not client.run_frames(part)["completed"]:
            raise ScenarioError("emulator did not complete %d frames" % part)
        count -= part


def boot(client, disk, base, timeout=60):
    """Start the game from the disk copy and store the disk manager as base snapshot."""
    client.call("load", {"path": os.path.abspath(disk)})
    client.resume()
    client.warp(True)
    try:
        deadline = time.monotonic() + timeout
        idle = pressed = 0
        while idle < 10:
            if time.monotonic() > deadline:
                raise ScenarioError("the game did not reach its menu")
            pc = client.state()["cpuPC"]
            idle = idle + 1 if pc in IDLE_LOOP else 0
            if 0x0881 <= pc <= 0x0884:  # intro of this disk version waits for a key
                client.key(32, True)
                time.sleep(0.05)
                client.key(32, False)
                pressed += 1
            time.sleep(0.02)
    finally:
        client.warp(False)
    client.pause()
    client.call("c64/snapshot/saveFile", {"path": os.path.abspath(base)})


def restore_mission(client, state):
    if len(state) != STATE_END - STATE_START + 1:
        raise ScenarioError("unexpected mission file size %d" % len(state))
    client.write_ram(STATE_START, state)
    for source, target, size in RESTORE:
        offset = source - STATE_START
        client.write_ram(target, state[offset:offset + size])
    for address, value in ((0x69, 0), (0x63, 0), (0x46, 0x12), (0x39, 0)):
        client.write_ram(address, [value])


def enter(client, icon):
    """Reset the stack and jump to the dispatcher with the chosen icon."""
    client.write_ram(0x07, [icon])
    # LDX #$FF, TXS, CLI, CLD, LDA #$35, STA $01, JMP dispatcher
    client.write_ram(STUB, [0xA2, 0xFF, 0x9A, 0x58, 0xD8, 0xA9, 0x35, 0x85, 0x01,
                            0x4C, DISPATCH & 255, DISPATCH >> 8])
    client.jump(STUB)


def tap(client, axis, timeout):
    """Hold the joystick for exactly one poll of the game, then release it.

    Menus poll about every eighth frame, so a tap of fixed length would move a
    cursor once or twice depending on the moment. Fire is ignored while the
    game's own delay counter $0E runs, hence the loop.
    """
    client.joystick(JOYSTICK_PORT, axis, True)
    try:
        for _ in range(20):
            if not trace.run_to(client, INPUT_DONE, timeout):
                break
            if any(client.ram(0x08, 3)):
                return
        raise ScenarioError("the game did not read the joystick")
    finally:
        client.joystick(JOYSTICK_PORT, axis, False)


def _step(client, step, timeout):
    for address, data in step.get("ram", {}).items():
        client.write_ram(number(address), bytes.fromhex(data))
    axis = AXES[step["joystick"]] if "joystick" in step else 0
    if axis:
        tap(client, axis, timeout)
    if "until" in step:
        address = number(step["until"])
        for _ in range(step.get("times", 1)):
            if not trace.run_to(client, address, timeout):
                raise ScenarioError("%s was not reached" % step["until"])
    elif axis:
        frames(client, 20)
    if "frames" in step:
        frames(client, step["frames"])


def check(client, expect):
    """Return a list of differences between the machine and the expectation."""
    wrong = []
    for address, data in expect.get("ram", {}).items():
        actual = client.ram(number(address), len(data) // 2).hex().upper()
        if actual != data.upper():
            wrong.append("%s is %s, expected %s" % (address, actual, data))
    if "x" in expect:
        actual = client.registers()["x"]
        if actual != expect["x"]:
            wrong.append("X is %d, expected %d" % (actual, expect["x"]))
    return wrong


def run(client, name, base, missions, disk, timeout=30):
    """Run one scenario; the machine is paused at the end. Returns differences."""
    table = load_all()
    mission, icon, steps = resolve(table, name)
    state = d64.D64(missions).program(mission)[1]
    client.pause()
    for item in client.call("c64/cpu/breakpoint/list")[0]["breakpoints"]:
        client.remove_breakpoint(item["address"])
    client.joystick(JOYSTICK_PORT, 31, False)
    if not client.call("c64/disk/directory", {"device": 8})[0].get("complete"):
        client.call("c64/attachDiskImage", {"path": os.path.abspath(disk), "device": 8})
    client.load_snapshot(base)
    client.pause()
    restore_mission(client, state)
    enter(client, icon)
    client.warp(True)
    try:
        for step in steps:
            _step(client, step, timeout)
    finally:
        client.warp(False)
    # A frame can end inside an instruction. Saving a snapshot finishes it, so
    # that every later reading describes the same moment.
    client.snapshot()
    return check(client, table[name].get("expect", {}))


def run_and_capture(client, name, base, missions, disk, directory):
    wrong = run(client, name, base, missions, disk)
    info, files = capture.collect(client)
    info["scenario"] = {"name": name, "differences": wrong}
    return wrong, info, capture.export(info, files, directory, name)
