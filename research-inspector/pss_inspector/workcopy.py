"""Start a separate, headless RetroDebugger with its own settings and disk copy.

The user's own RetroDebugger session, its settings and the original D64 are never
touched: the disk is copied and a macOS sandbox profile denies writes to the
folders that hold the originals.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import time

from .backend import RetroDebugger
from .websocket import WebSocketError

WORK_PORT = 3564
_BINARY = "Contents/MacOS/Retro Debugger"


class WorkCopyError(Exception):
    pass


def default_directory():
    return os.environ.get("PSS_WORK_DIR") or os.path.expanduser(
        "~/Library/Application Support/PSS Research Inspector/work")


def file_hash(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _profile(protected):
    rules = ["(version 1)", "(allow default)"]
    rules += ["(deny file-write* (subpath %s))" % json.dumps(os.path.realpath(p)) for p in protected]
    return "\n".join(rules) + "\n"


def _answers(port):
    try:
        with RetroDebugger(port=port, timeout=2) as client:
            return client.state()["isRunning"]
    except (WebSocketError, TimeoutError):
        return False


def _write_settings(folder, port):
    """Headless runs read their settings from RetroDebugger-tests."""
    with open(os.path.join(folder, "settings.hjson"), "w") as handle:
        handle.write("{\n  RunDebuggerServerWebSockets: true\n"
                     "  RunDebuggerServerWebSocketsPort: %d\n}\n" % port)
    open(os.path.join(folder, ".mt-settings-complete"), "a").close()


def start(app, disk, directory, port=WORK_PORT, timeout=40):
    """Prepare the work directory, start the emulator and return its process id."""
    if not os.path.isfile(os.path.join(app, _BINARY)):
        raise WorkCopyError("%s is not a RetroDebugger application" % app)
    if _answers(port):
        raise WorkCopyError("port %d is already in use by an emulator" % port)
    home = os.path.join(directory, "home")
    settings = os.path.join(home, "Library", "RetroDebugger-tests")
    os.makedirs(settings, exist_ok=True)
    os.makedirs(os.path.join(home, "Documents"), exist_ok=True)
    os.makedirs(os.path.join(home, "Library", "Caches"), exist_ok=True)
    target_app = os.path.join(directory, "Retro Debugger.app")
    if not os.path.isdir(target_app):
        shutil.copytree(app, target_app, symlinks=True)
    target_disk = os.path.join(directory, "work.d64")
    shutil.copyfile(disk, target_disk)
    profile = os.path.join(directory, "work.sb")
    with open(profile, "w") as handle:
        handle.write(_profile([os.path.dirname(os.path.abspath(disk)),
                               os.path.expanduser("~/Library/RetroDebugger")]))
    env = dict(os.environ, HOME=home, CFFIXED_USER_HOME=home)
    command = ["/usr/bin/sandbox-exec", "-f", profile, os.path.join(target_app, _BINARY),
               "--headless", "-c64"]
    # The very first run only creates default settings, ignores ours and quits.
    first_run = not os.path.exists(os.path.join(settings, "settings.dat"))
    for initialise in ([True, False] if first_run else [False]):
        _write_settings(settings, port)
        with open(os.path.join(directory, "emulator.log"), "w") as log:
            process = subprocess.Popen(command, cwd=directory, env=env, stdin=subprocess.DEVNULL,
                                       stdout=log, stderr=log, start_new_session=True)
        if initialise:
            try:
                process.wait(20)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(10)
    with open(os.path.join(directory, "emulator.pid"), "w") as handle:
        handle.write(str(process.pid))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise WorkCopyError("emulator stopped at startup, see emulator.log")
        if _answers(port):
            return process.pid
        time.sleep(0.25)
    process.terminate()
    raise WorkCopyError("emulator did not open port %d" % port)


def stop(directory):
    """Stop only the emulator that ``start`` launched from this directory."""
    path = os.path.join(directory, "emulator.pid")
    if not os.path.exists(path):
        raise WorkCopyError("no emulator was started from %s" % directory)
    with open(path) as handle:
        pid = int(re.sub(r"\D", "", handle.read()) or 0)
    command = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "command="],
                             stdout=subprocess.PIPE).stdout.decode()
    if os.path.join(directory, "Retro Debugger.app") not in command:
        os.remove(path)
        raise WorkCopyError("process %d is no longer this work copy" % pid)
    os.kill(pid, 15)
    os.remove(path)
