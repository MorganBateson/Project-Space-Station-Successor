"""Parser for the VICE 3.10 snapshot modules this tool relies on."""

import struct

MAGIC = b"VICE Snapshot File\x1a"
VERSION_MAGIC = b"VICE Version\x1a"


class SnapshotError(Exception):
    pass


def modules(data):
    """Return {name: ((major, minor), payload)} for every module."""
    if not data.startswith(MAGIC) or len(data) < 37:
        raise SnapshotError("not a VICE snapshot")
    pos = 37  # magic (19), format version (2), machine name (16)
    if data[pos:pos + 13] == VERSION_MAGIC:
        pos += 21  # version magic (13), version (4), revision (4)
    found = {}
    while pos < len(data):
        if pos + 22 > len(data):
            raise SnapshotError("truncated module header at %d" % pos)
        name = data[pos:pos + 16].split(b"\0")[0].decode("latin1")
        size = struct.unpack_from("<I", data, pos + 18)[0]
        if size < 22 or pos + size > len(data):
            raise SnapshotError("invalid size for module %r" % name)
        found[name] = ((data[pos + 16], data[pos + 17]), data[pos + 22:pos + size])
        pos += size
    return found


def decode(data):
    """Extract CPU registers, 64 KiB RAM, and VIC-II registers."""
    mods = modules(data)
    try:
        cpu_version, cpu = mods["MAINCPU"]
        mem = mods["C64MEM"][1]
        vic_version, vic = mods["VIC-II"]
    except KeyError as exc:
        raise SnapshotError("module %s is missing" % exc)
    # Only the layouts written by VICE 3.9 and 3.10 were checked against real files.
    if cpu_version != (1, 4) or vic_version != (1, 3):
        raise SnapshotError("unsupported module versions: MAINCPU %s, VIC-II %s"
                            % (cpu_version, vic_version))
    clock, a, x, y, sp, pc, p = struct.unpack_from("<QBBBBHB", cpu)
    if len(mem) < 4 + 65536:
        raise SnapshotError("C64MEM is too short")
    raster_cycle, _, raster_line = struct.unpack_from("<III", vic, 1 + 0x40)
    return {
        "cpu": {"pc": pc, "a": a, "x": x, "y": y, "sp": sp, "p": p, "clock": clock},
        "port": {"data": mem[0], "dir": mem[1], "exrom": mem[2], "game": mem[3]},
        "ram": mem[4:4 + 65536],
        "vic": vic[1:1 + 0x2F],
        "raster_line": raster_line,
        "raster_cycle": raster_cycle,
    }
