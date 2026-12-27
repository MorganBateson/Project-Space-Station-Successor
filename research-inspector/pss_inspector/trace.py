"""Breakpoint and single-step runs. These steer the emulator: work copy only."""

import time

from . import disasm


def run_to(client, address, timeout):
    """Resume until ``address`` is about to execute. Returns False on timeout.

    The machine is paused on return in both cases, and the breakpoint is removed.
    """
    present = [b["address"] for b in client.call("c64/cpu/breakpoint/list")[0]["breakpoints"]]
    if address not in present:
        client.add_breakpoint(address)
    try:
        client.resume()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            state = client.state()
            if state["isPaused"]:
                return state["cpuPC"] == address
            time.sleep(0.01)
        client.pause()
        return False
    finally:
        if address not in present:
            client.remove_breakpoint(address)


def steps(client, count):
    """Yield (cpu before, instruction, cycles used) for ``count`` single steps."""
    for _ in range(count):
        cpu = client.registers()
        code = client.cpu_memory(cpu["pc"], min(3, 65536 - cpu["pc"]))
        ins = disasm.decode({(cpu["pc"] + i) & 0xFFFF: b for i, b in enumerate(code + b"\0\0")}, cpu["pc"])
        start = client.counters()["cycle"]
        client.step()
        yield cpu, ins, client.counters()["cycle"] - start
