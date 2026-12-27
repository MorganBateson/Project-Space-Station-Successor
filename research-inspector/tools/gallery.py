"""Capture every scenario and the launch sequence as unmodified emulator PNGs.

Work is divided over one or more running work copies. The PNG files are the bytes
RetroDebugger returns; only the contact sheet is composed (needs Pillow).
"""

import argparse
import csv
import hashlib
import json
import os
import queue
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pss_inspector import capture, scenarios, trace  # noqa: E402
from pss_inspector.backend import RetroDebugger  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ASCENT_TICK = 0x2995  # LCHC, once per tick of the ascent
WEATHER_PASSED = 0x2D7A  # LCHC, right after the weather check at T-3 seconds
ATTEMPTS = 8
MESSAGE_FRAMES = 300  # lets the game print why a launch was refused


class LaunchAborted(Exception):
    """The game itself called the launch off because of the weather."""


def run_to_tick(client, phase, ticks):
    """Stop in the ascent at an exact phase ($74) and number of ticks left ($75)."""
    for _ in range(400):
        if not trace.run_to(client, ASCENT_TICK, 10):
            break
        if tuple(client.ram(0x74, 2)) == (phase, ticks):
            return
    raise scenarios.ScenarioError("phase %d with %d ticks was not reached" % (phase, ticks))


def film(client, job, folder, rows):
    """Follow one launch and take a picture at every listed game state."""
    for shot in job["film"]:
        client.warp(True)
        try:
            if shot.get("weather") and not trace.run_to(client, WEATHER_PASSED, 3):
                raise LaunchAborted()
            for step in shot.get("steps", []):
                scenarios._step(client, step, 30)
            if "tick" in shot:
                run_to_tick(client, *shot["tick"])
                scenarios.frames(client, 8)  # let the game draw this tick
        finally:
            client.warp(False)
        shoot(client, folder, shot["file"], job["scenario"] + " (lanceerfilm)", shot["caption"], rows)


def shoot(client, folder, name, scenario, caption, rows, expected=None):
    """Store one screen together with the machine state it belongs to."""
    client.snapshot()  # finish the instruction a frame may have ended in
    info, files = capture.collect(client)
    ram = files["ram.bin"]
    png = files["screen.png"]
    with open(os.path.join(folder, name + ".png"), "wb") as handle:
        handle.write(png)
    rows.append({
        "file": name + ".png", "scenario": scenario, "state": caption,
        "pc": "$%04X" % info["cpu"]["pc"], "module": "$%02X" % ram[0x46],
        "launch_phase": ram[0x74] if ram[0x46] in (0x13, 0x14) else "",
        "operations_budget_M": ram[0x36E:0x371].hex().lstrip("0") or "0",
        "verified": info["checks"]["verified"],
        "differences": "; ".join(expected or []),
        "screen_sha256": hashlib.sha256(png).hexdigest(),
    })


def run_job(client, base, disk, args, job, folder, rows):
    name = job["scenario"]
    wrong = scenarios.run(client, name, base, args.missions, disk)
    if "film" not in job:
        shoot(client, folder, job["file"], name, job["caption"], rows, wrong)
        if "message" in job:
            client.warp(True)
            scenarios.frames(client, job["message"].get("frames", MESSAGE_FRAMES))
            client.warp(False)
            shoot(client, folder, job["message"]["file"], name + " (vervolg)",
                  job["message"]["caption"], rows)
        return
    for attempt in range(ATTEMPTS):
        if attempt:
            scenarios.run(client, name, base, args.missions, disk)
        # The weather is random. Another starting moment gives other weather.
        scenarios.frames(client, 1 + attempt * 7)
        taken = []
        try:
            film(client, job, folder, taken)
        except LaunchAborted:
            print("       launch %d called off by the game's weather rule" % (attempt + 1), flush=True)
            continue
        rows.extend(taken)
        return
    raise scenarios.ScenarioError("every launch was called off")


def worker(port, work_dir, jobs, args, folder, rows, errors):
    with RetroDebugger(port=port, timeout=60, allow_control=True) as client:
        while True:
            try:
                job = jobs.get_nowait()
            except queue.Empty:
                return
            try:
                run_job(client, os.path.join(work_dir, "base.vsf"), os.path.join(work_dir, "work.d64"),
                        args, job, folder, rows)
                print("ok     %s%s" % (job["scenario"], " (film)" if "film" in job else ""), flush=True)
            except Exception as exc:
                errors.append("%s: %s" % (job["scenario"], exc))
                print("FAILED %s: %s" % (job["scenario"], exc), flush=True)


def contact_sheet(folder, rows, target, columns=5):
    from PIL import Image, ImageDraw, ImageFont
    font = small = None
    for path in ("/System/Library/Fonts/Supplemental/Arial.ttf",):
        if os.path.exists(path):
            font, small = ImageFont.truetype(path, 22), ImageFont.truetype(path, 18)
    unique, seen = [], {}
    for row in rows:
        if row["screen_sha256"] in seen:
            seen[row["screen_sha256"]].append(row)
        else:
            seen[row["screen_sha256"]] = [row]
            unique.append(row)
    width, height, gap, text = 576, 408, 16, 96
    lines = (len(unique) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * (width + gap) + gap, lines * (height + text + gap) + gap), "#f2f2f2")
    draw = ImageDraw.Draw(sheet)
    for i, row in enumerate(unique):
        x, y = gap + i % columns * (width + gap), gap + i // columns * (height + text + gap)
        with Image.open(os.path.join(folder, row["file"])) as image:
            sheet.paste(image.convert("RGB").resize((width, height), Image.NEAREST), (x, y))
        same = [r["file"][:2] for r in seen[row["screen_sha256"]][1:]]
        draw.text((x, y + height + 6), "%s  %s" % (row["file"][:2], row["state"]), fill="#111111", font=font)
        draw.text((x, y + height + 36), "Scenario: %s" % row["scenario"], fill="#444444", font=small)
        if same:
            draw.text((x, y + height + 62), "Zelfde beeld als: %s" % ", ".join(same), fill="#444444", font=small)
    sheet.save(target)
    return len(unique)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--missions", required=True)
    parser.add_argument("--work", action="append", required=True, metavar="PORT=DIR")
    parser.add_argument("--out", required=True, help="new folder outside Git")
    args = parser.parse_args()
    with open(os.path.join(HERE, "gallery.json")) as handle:
        plan = json.load(handle)
    missing = set(scenarios.load_all()) - {j["scenario"] for j in plan if "film" not in j}
    if missing:
        parser.error("gallery.json lacks scenarios: %s" % ", ".join(sorted(missing)))
    folder = os.path.join(args.out, "schermen")
    os.makedirs(folder)
    jobs, rows, errors, threads = queue.Queue(), [], [], []
    for job in sorted(plan, key=lambda j: "film" not in j):  # the longest job first
        jobs.put(job)
    for item in args.work:
        port, _, directory = item.partition("=")
        threads.append(threading.Thread(target=worker, args=(int(port), directory, jobs, args, folder, rows, errors)))
    started = time.monotonic()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    rows.sort(key=lambda row: row["file"])
    if not jobs.empty():
        errors.append("%d jobs were not run" % jobs.qsize())
    with open(os.path.join(args.out, "overzicht.csv"), "w", newline="", encoding="utf-8-sig") as handle:
        table = csv.DictWriter(handle, fieldnames=list(rows[0]), delimiter=";")
        table.writeheader()
        table.writerows(rows)
    count = contact_sheet(folder, rows, os.path.join(args.out, "contact-sheet.png"))
    bad = [r["file"] for r in rows if r["differences"] or not r["verified"]]
    print("%d images, %d unique, %d not verified or unexpected %s, %d errors, %.0f s"
          % (len(rows), count, len(bad), bad, len(errors), time.monotonic() - started))
    return 1 if errors or bad else 0


if __name__ == "__main__":
    sys.exit(main())
