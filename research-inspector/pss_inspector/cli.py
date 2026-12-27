"""Command line interface of the PSS Research Inspector."""

import argparse
import json
import os
import sys

from . import __version__, capture, d64, disasm, scenarios, trace, vsf, workcopy
from .backend import DEFAULT_PORT, ApiError, ControlNotAllowed, RetroDebugger
from .websocket import WebSocketError


def address(text):
    value = int(text.replace("$", "0x"), 0)
    if not 0 <= value <= 0xFFFF:
        raise argparse.ArgumentTypeError("address outside $0000-$FFFF")
    return value


def cmd_check(client, args):
    hello = client.hello()
    state = client.state()
    print("%s %s, protocol %s" % (hello["serverName"], hello["serverVersion"], hello["protocolVersion"]))
    print("C64 running: %s, paused: %s, PC $%04X" % (state["isRunning"], state["isPaused"], state["cpuPC"]))
    return 0


def cmd_capture(client, args):
    info, files = capture.collect(client)
    target = capture.export(info, files, args.out or capture.default_directory(), args.label)
    cpu = info["cpu"]
    print("PC $%(pc)04X A $%(a)02X X $%(x)02X Y $%(y)02X SP $%(sp)02X P $%(p)02X" % cpu)
    v = info["vic"]
    print("VIC-II %s, screen $%04X, charset $%04X, bitmap $%04X"
          % (v["mode"], v["screen"], v["charset"], v["bitmap"]))
    print(json.dumps(info["checks"]))
    print("saved: %s" % target)
    if args.require_verified and not info["checks"]["verified"]:
        return 1
    return 0


def cmd_disasm(client, args):
    memory = client.cpu_memory()
    print("\n".join(disasm.listing(memory, args.start, args.end)))
    return 0


def cmd_run_to(client, args):
    hit = trace.run_to(client, args.address, args.timeout)
    print("%s, PC $%04X" % ("hit" if hit else "not reached", client.state()["cpuPC"]))
    return 0 if hit else 1


def cmd_trace(client, args):
    if not client.state()["isPaused"]:
        client.pause()
    for cpu, ins, cycles in trace.steps(client, args.count):
        print("%04X  %-14s A=%02X X=%02X Y=%02X SP=%02X P=%02X  %d cycles"
              % (cpu["pc"], ins["text"], cpu["a"], cpu["x"], cpu["y"], cpu["sp"], cpu["p"], cycles))
    return 0


def cmd_pause(client, args):
    client.pause()
    return 0


def cmd_resume(client, args):
    client.resume()
    return 0


def _work_files(args):
    folder = args.work_dir or workcopy.default_directory()
    return os.path.join(folder, "work.d64"), os.path.join(folder, "base.vsf")


def cmd_boot(client, args):
    disk, base = _work_files(args)
    scenarios.boot(client, disk, base)
    print("base snapshot: %s" % base)
    return 0


def cmd_scenario(client, args):
    disk, base = _work_files(args)
    names = list(scenarios.load_all()) if args.names == ["all"] else args.names
    failed = 0
    for name in names:
        try:
            wrong, info, target = scenarios.run_and_capture(
                client, name, base, args.missions, disk, args.out or capture.default_directory())
        except (scenarios.ScenarioError, TimeoutError) as exc:
            print("FAILED %-17s %s" % (name, exc), flush=True)
            failed += 1
            continue
        failed += bool(wrong)
        print("%s %-17s PC $%04X ram %s  %s" % ("FAILED" if wrong else "ok    ", name, info["cpu"]["pc"],
                                                info["ram_sha256"][:12], "; ".join(wrong) or target), flush=True)
    return 1 if failed else 0


def cmd_scenarios(args):
    for name, entry in scenarios.load_all().items():
        print("%-17s %s" % (name, entry["about"]))
    return 0


def cmd_work_start(args):
    before = workcopy.file_hash(args.disk)
    pid = workcopy.start(args.app, args.disk, args.work_dir or workcopy.default_directory(), args.work_port)
    print("work copy running: process %d, port %d" % (pid, args.work_port))
    print("original disk unchanged: %s" % (workcopy.file_hash(args.disk) == before))
    return 0


def cmd_work_stop(args):
    workcopy.stop(args.work_dir or workcopy.default_directory())
    return 0


def cmd_vsf(args):
    with open(args.file, "rb") as handle:
        snap = vsf.decode(handle.read())
    print(json.dumps({"cpu": snap["cpu"], "port": snap["port"], "vic": snap["vic"].hex(),
                      "raster_line": snap["raster_line"]}, indent=2))
    return 0


def cmd_disk(args):
    disk = d64.D64(args.file)
    for entry in disk.directory():
        try:
            raw = disk.chain(entry["track"], entry["sector"])
            start, size = raw[0] | raw[1] << 8, len(raw) - 2
            where = "$%04X-$%04X" % (start, start + size - 1)
        except (d64.DiskError, IndexError) as exc:
            where = "unreadable: %s" % exc
        print("%-16s %3d blocks  %s" % (entry["name"], entry["blocks"], where))
    return 0


def parser():
    top = argparse.ArgumentParser(prog="pss-inspector", description=__doc__)
    top.add_argument("--version", action="version", version=__version__)
    top.add_argument("--host", default="127.0.0.1", help="loopback address (127.0.0.1 or ::1)")
    top.add_argument("--port", type=int, default=DEFAULT_PORT)
    top.add_argument("--timeout", type=float, default=10.0)
    top.add_argument("--allow-control", action="store_true",
                     help="allow commands that change emulator state; use on a work copy")
    sub = top.add_subparsers(dest="command", required=True)

    def add(name, func, text, online=True):
        cmd = sub.add_parser(name, help=text)
        cmd.set_defaults(func=func, online=online)
        return cmd

    add("check", cmd_check, "non-destructive connection test")
    cmd = add("capture", cmd_capture, "save registers, RAM, VIC-II state, screen and snapshot")
    cmd.add_argument("--label", default="capture")
    cmd.add_argument("--out", help="target directory (default: local application support folder)")
    cmd.add_argument("--require-verified", action="store_true",
                     help="fail unless the paused machine matched on every check")
    cmd = add("disasm", cmd_disasm, "disassemble CPU-visible memory")
    cmd.add_argument("start", type=address)
    cmd.add_argument("end", type=address)
    cmd = add("run-to", cmd_run_to, "run to an address and stay paused [control]")
    cmd.add_argument("address", type=address)
    cmd.add_argument("--timeout", dest="timeout", type=float, default=argparse.SUPPRESS)
    cmd = add("trace", cmd_trace, "pause and single-step [control]")
    cmd.add_argument("count", type=int)
    add("pause", cmd_pause, "pause the emulator [control]")
    add("resume", cmd_resume, "resume the emulator [control]")
    cmd = add("vsf", cmd_vsf, "decode a VICE snapshot file", online=False)
    cmd.add_argument("file")
    cmd = add("disk", cmd_disk, "list a D64 image with load ranges", online=False)
    cmd.add_argument("file")
    cmd = add("work-start", cmd_work_start, "start an isolated headless emulator on a disk copy", online=False)
    cmd.add_argument("--app", required=True, help="path of Retro Debugger.app")
    cmd.add_argument("--disk", required=True, help="D64 to copy; the original stays read-only")
    cmd.add_argument("--work-dir")
    cmd.add_argument("--work-port", type=int, default=workcopy.WORK_PORT)
    cmd = add("boot", cmd_boot, "boot the game in the work copy and store the base snapshot [control]")
    cmd.add_argument("--work-dir")
    add("scenarios", cmd_scenarios, "list the research scenarios", online=False)
    cmd = add("scenario", cmd_scenario, "run scenarios and capture the result [control]")
    cmd.add_argument("names", nargs="+", help="scenario names, or 'all'")
    cmd.add_argument("--missions", required=True, help="D64 with readable APPROVED, EVA and RESEARCH .MIS files")
    cmd.add_argument("--work-dir")
    cmd.add_argument("--out")
    cmd = add("work-stop", cmd_work_stop, "stop the isolated emulator", online=False)
    cmd.add_argument("--work-dir")
    return top


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if not args.online:
            return args.func(args)
        with RetroDebugger(args.host, args.port, args.timeout, args.allow_control) as client:
            return args.func(client, args)
    except (ApiError, ControlNotAllowed, WebSocketError, TimeoutError, OSError,
            vsf.SnapshotError, d64.DiskError, workcopy.WorkCopyError,
            scenarios.ScenarioError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
