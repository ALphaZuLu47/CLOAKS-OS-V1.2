"""Which keyboards, mice, touchpads and touchscreens are connected right now.

Read from /proc/bus/input/devices (no privileges needed), so plugging in a USB or
Bluetooth keyboard or mouse is noticed within a few seconds. The shell uses this to
show a pointer and hover highlights when there's a mouse, and to keep the on-screen
keyboard out of the way when there's a real keyboard (Settings › Keyboard, mouse, touch).
"""
from __future__ import annotations

import os
from pathlib import Path

# CLOAK_INPUT_DEVICES: a stand-in file for development and screenshots
DEVICES = Path(os.environ.get("CLOAK_INPUT_DEVICES", "/proc/bus/input/devices"))

EV_KEY, EV_REL, EV_ABS = 1, 2, 3
INPUT_PROP_POINTER, INPUT_PROP_DIRECT = 0, 1
BTN_LEFT, BTN_TOUCH, BTN_TOOL_FINGER = 0x110, 0x14A, 0x145
REL_X = 0
ABS_X, ABS_MT_POSITION_X = 0, 0x35
# Letter keys: a keyboard has these; power buttons, lid switches and remotes don't
LETTERS = [16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 30, 31, 32, 33, 34, 35, 36, 37, 38, 44, 45, 46, 47, 48, 49, 50]
# Virtual or helper devices that aren't something a person plugged in
IGNORE = ("ydotool", "virtual", "uinput", "Power Button", "Sleep Button", "Lid Switch", "Video Bus", "PC Speaker", "HDA ")


def _word_bits(words: str) -> set[int]:
    # Word size is the platform's long: 64 bits on the 64-bit systems CLOAK runs on.
    out = set()
    for i, w in enumerate(reversed(words.split())):
        v = int(w, 16)
        out |= {i * 64 + b for b in range(64) if v >> b & 1}
    return out


def parse(text: str) -> list[dict]:
    devices = []
    for block in text.strip().split("\n\n"):
        d = {"name": "", "bits": {}, "handlers": ""}
        for line in block.splitlines():
            if line.startswith("N: Name="):
                d["name"] = line[8:].strip().strip('"')
            elif line.startswith("H: Handlers="):
                d["handlers"] = line[12:]
            elif line.startswith("B: "):
                k, _, v = line[3:].partition("=")
                d["bits"][k] = _word_bits(v)
        if not d["name"] or any(x.lower() in d["name"].lower() for x in IGNORE):
            continue
        ev, key, rel, abs_, prop = (d["bits"].get(k, set()) for k in ("EV", "KEY", "REL", "ABS", "PROP"))
        kind = None
        if EV_ABS in ev and (ABS_X in abs_ or ABS_MT_POSITION_X in abs_) and INPUT_PROP_DIRECT in prop:
            kind = "touchscreen"
        elif EV_ABS in ev and BTN_TOOL_FINGER in key and (INPUT_PROP_POINTER in prop or BTN_LEFT in key):
            kind = "touchpad"
        elif EV_REL in ev and REL_X in rel and BTN_LEFT in key:
            kind = "mouse"
        elif EV_KEY in ev and sum(k in key for k in LETTERS) >= 20 and "kbd" in d["handlers"]:
            kind = "keyboard"
        if kind:
            devices.append({"name": d["name"], "kind": kind})
    return devices


def detect(path: Path | None = None) -> dict:
    try:
        devs = parse((path or DEVICES).read_text())
    except OSError:
        devs = []
    kinds = {d["kind"] for d in devs}
    return {"keyboard": "keyboard" in kinds, "mouse": "mouse" in kinds or "touchpad" in kinds,
            "touchscreen": "touchscreen" in kinds, "devices": devs}
