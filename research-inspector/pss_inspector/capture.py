"""Collect one emulator state, cross-check it and export it locally."""

import datetime
import hashlib
import json
import os
import time

from . import vic, vsf

# $D011 bit 7, $D012 and $D019/$D01E/$D01F change while the machine runs or on read,
# and unconnected bits read as 1. Only stored bits are compared.
_VIC_MASKS = {0x11: 0x7F, 0x12: 0, 0x13: 0, 0x14: 0, 0x16: 0x1F, 0x18: 0xFE,
              0x19: 0, 0x1A: 0x0F, 0x1E: 0, 0x1F: 0}


def default_directory():
    override = os.environ.get("PSS_CAPTURE_DIR")
    if override:
        return override
    return os.path.expanduser("~/Library/Application Support/PSS Research Inspector/captures")


def vic_differences(api, stored):
    diff = []
    for reg in range(0x2F):
        keep = _VIC_MASKS.get(reg, 0x0F if reg >= 0x20 else 0xFF)
        if (api[reg] ^ stored[reg]) & keep:
            diff.append(reg)
    return diff


def _settled_cpu(client, paused):
    """The displayed registers lag by up to one UI frame; let them catch up."""
    cpu = client.displayed_cpu()
    deadline = time.monotonic() + 1.0
    while paused and time.monotonic() < deadline:
        time.sleep(0.05)
        latest = client.displayed_cpu()
        if latest == cpu and latest["pc"] == client.state()["cpuPC"]:
            break
        cpu = latest
    return client.displayed_cpu()


def collect(client):
    """Read a coherent snapshot plus the independent API views of the same machine."""
    paused = client.state()["isPaused"]
    before = client.counters()
    api_cpu = _settled_cpu(client, paused)
    api_ram = client.ram()
    api_vic = client.vic()
    cia2 = client.cia(1)
    screen_info, png = client.screen_png()
    raw = client.snapshot()
    after = client.counters()
    snap = vsf.decode(raw)
    ram_diff = [i for i in range(65536) if api_ram[i] != snap["ram"][i]]
    cpu_diff = [k for k in ("pc", "a", "x", "y", "sp", "p") if api_cpu[k] != snap["cpu"][k]]
    checks = {
        "paused": paused,
        "machine_stood_still": before["cycle"] == after["cycle"],
        "cpu_differences": cpu_diff,
        "ram_different_bytes": len(ram_diff),
        "ram_first_differences": ["$%04X" % a for a in ram_diff[:16]],
        "vic_different_registers": ["$%04X" % (0xD000 + r) for r in vic_differences(api_vic, snap["vic"])],
    }
    # A running machine moves on between the calls, so only a pause proves equality.
    checks["verified"] = bool(paused and checks["machine_stood_still"] and not cpu_diff
                              and not ram_diff and not checks["vic_different_registers"])
    state = vic.decode(api_vic, cia2[0], cia2[2])
    return {
        "cpu": snap["cpu"], "port": snap["port"], "counters": after,
        "raster": [snap["raster_line"], snap["raster_cycle"]],
        "vic": state, "vic_registers": api_vic.hex(),
        "sprite_pointers": vic.sprite_pointers(snap["ram"], state["screen"]),
        "screen_image": screen_info, "checks": checks,
        "ram_sha256": hashlib.sha256(snap["ram"]).hexdigest(),
    }, {"ram.bin": snap["ram"], "screen.png": png, "machine.vsf": raw}


def export(info, files, directory, label):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in label)
    target = os.path.join(directory, "%s-%s" % (stamp, safe))
    os.makedirs(target)
    for name, data in files.items():
        with open(os.path.join(target, name), "wb") as handle:
            handle.write(data)
    with open(os.path.join(target, "state.json"), "w") as handle:
        json.dump(info, handle, indent=2)
    return target
