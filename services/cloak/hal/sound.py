"""Speakers and microphones, through PipeWire: which there are, which one is used, and a quick test of each.

PipeWire runs in the screen's session (see hal.session_env). Bluetooth, USB and HDMI sound all
show up here as outputs and inputs by themselves.
"""
from __future__ import annotations

import io
import json
import math
import re
import shutil
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

from . import _run, session_env

KINDS = {"output": "Audio/Sink", "input": "Audio/Source"}


def available() -> bool:
    return bool(shutil.which("pw-dump") and shutil.which("wpctl"))


def parse(dump: list[dict]) -> dict[str, list[dict]]:
    """What `pw-dump` prints -> {"output": [...], "input": [...]}."""
    defaults: dict[str, str] = {}
    for o in dump:
        if str(o.get("type", "")).endswith("Metadata") and (o.get("props") or {}).get("metadata.name") == "default":
            for m in o.get("metadata") or []:
                if m.get("key") in ("default.audio.sink", "default.audio.source") and isinstance(m.get("value"), dict):
                    defaults[m["key"]] = m["value"].get("name", "")
    out: dict[str, list[dict]] = {"output": [], "input": []}
    for o in dump:
        p = (o.get("info") or {}).get("props") or {}
        for kind, cls in KINDS.items():
            if str(o.get("type", "")).endswith("Node") and p.get("media.class") == cls:
                name = str(p.get("node.name", ""))
                via = "bluetooth" if name.startswith("bluez") or p.get("device.api") == "bluez5" else "usb" if ".usb-" in name or p.get("device.bus") == "usb" else \
                      "hdmi" if "hdmi" in name.lower() else "built-in"
                out[kind].append({"id": o["id"], "name": str(p.get("node.description") or p.get("node.nick") or name)[:80], "node": name, "via": via,
                                  "address": str(p.get("api.bluez5.address", "")).upper(),
                                  "current": name != "" and name == defaults.get("default.audio." + ("sink" if kind == "output" else "source"))})
    return out


def devices() -> dict[str, list[dict]]:
    if not available():
        return {"output": [], "input": []}
    r = _run(["pw-dump"], timeout=8)
    try:
        return parse(json.loads(r.stdout)) if r.returncode == 0 else {"output": [], "input": []}
    except (ValueError, TypeError, KeyError, AttributeError):
        return {"output": [], "input": []}


def use(kind: str, node: str) -> str:
    """Make it the one everything uses; PipeWire remembers it. Returns what went wrong, or ""."""
    d = next((x for x in devices()[kind] if x["node"] == node), None)
    if not d:
        return "It isn't connected any more"
    r = _run(["wpctl", "set-default", str(d["id"])])
    return "" if r.returncode == 0 else (r.stderr.strip() or "That didn't work")


def chime(rate: int = 48000) -> bytes:
    """Two soft notes, as a WAV."""
    frames = []
    for i in range(int(rate * 1.1)):
        t, v = i / rate, 0.0
        for start, hz in ((0.0, 523.25), (0.28, 783.99)):
            if t >= start:
                v += 0.28 * math.exp(-5 * (t - start)) * math.sin(2 * math.pi * hz * (t - start)) * min(1, (t - start) * 200)
        frames.append(struct.pack("<h", int(max(-1, min(1, v)) * 32000)) * 2)
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(frames))
    return b.getvalue()


def loudness(data: bytes) -> int:
    """How loud a recording was, 0 to 100: a mic that picks up nothing gives 0 or close to it."""
    n = len(data) // 2
    if not n:
        return 0
    s = struct.unpack(f"<{n}h", data[:n * 2])
    mean = sum(s) / n
    step = max(1, n // 40)
    rms = max(math.sqrt(sum((x - mean) ** 2 for x in s[i:i + step]) / len(s[i:i + step])) for i in range(0, n, step))
    return 0 if rms < 1 else max(0, min(100, round(100 + 100 * math.log10(rms / 9000) / 2.2)))


def test(kind: str, node: str) -> dict:
    """Play the chime on a speaker, or listen to a microphone for three seconds and play that back."""
    if not shutil.which("pw-play") or not shutil.which("pw-record"):
        return {"ok": False, "reason": "PipeWire's tools aren't installed"}
    if not re.fullmatch(r"[\w.:+-]{1,200}", node):
        return {"ok": False, "reason": "No such device"}
    with tempfile.TemporaryDirectory(prefix="cloak-sound-") as d:
        f = Path(d) / "a.wav"
        if kind == "output":
            f.write_bytes(chime())
            r = _run(["pw-play", "--target", node, str(f)], timeout=8)
            return {"ok": r.returncode == 0, "reason": r.stderr.strip()[:200]}
        p = subprocess.Popen(["pw-record", "--target", node, "--rate", "16000", "--channels", "1", "--format", "s16", str(f)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, env=session_env())
        try:
            p.wait(3)
        except subprocess.TimeoutExpired:
            p.send_signal(2)                 # as Ctrl+C: it then finishes the file
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                p.kill()
        try:
            data = f.read_bytes()[44:]
        except OSError:
            data = b""
        if len(data) < 16000:
            return {"ok": False, "reason": "Nothing came from that microphone"}
        _run(["pw-play", str(f)], timeout=8)
        return {"ok": True, "level": loudness(data)}
