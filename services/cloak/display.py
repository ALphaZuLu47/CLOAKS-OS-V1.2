"""Screen resolution and size: automatic, with manual overrides.

cloakd is a system service and can't touch the screen, so this works the same way as
app launching: cloakd writes what it wants to /run/cloak/session/display.json, and the
session agent (running inside the labwc session) reads the screens with `wlr-randr
--json`, applies the choice with `wlr-randr`, and reports the screens back in
outputs.json.

* Resolution: "auto" uses the screen's own preferred mode (its native resolution).
* Size (the compositor's scale, which enlarges everything, apps included): "auto"
  picks one from the screen's pixel density and physical size, so a 4K TV, a 27"
  monitor and a 7" touchscreen all come out comfortable.
* Rotation: landscape, portrait, or either upside down, for screens mounted on
  their side or hung from a cabinet.
* A manual change has to be confirmed within 15 seconds or it is undone, so a mode
  the screen can't show never leaves you with a black screen.

Status: logic tested here; wlr-randr on real screens NOT YET RUN on hardware.
"""
from __future__ import annotations

import json
import math
import re
import secrets
import time
from pathlib import Path
from typing import Any

# Rotation: what the person sees, mapped to wlr-randr's --transform
ROTATIONS = {"landscape": "normal", "portrait": "90", "landscape-flipped": "180", "portrait-flipped": "270"}
SCALES = (1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 3.0)
TEXT_SIZES = (0.85, 1.0, 1.15, 1.3, 1.5)
CONFIRM_SECONDS = 15
MIN_LOGICAL = (1280, 720)   # the smallest layout CLOAK's shell is designed for


def parse_resolution(v: str) -> tuple[int, int, float | None] | None:
    m = re.fullmatch(r"(\d{3,5})x(\d{3,5})(?:@(\d{2,3}(?:\.\d+)?))?", v)
    return (int(m[1]), int(m[2]), float(m[3]) if m[3] else None) if m else None


def validate_resolution(v: Any) -> str:
    if v == "auto" or (isinstance(v, str) and parse_resolution(v)):
        return v
    raise ValueError('must be "auto" or a resolution such as 1920x1080 or 1920x1080@60')


def validate_scale(v: Any) -> Any:
    if v == "auto":
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 0.75 <= v <= 3:
        return round(float(v) * 4) / 4
    raise ValueError('must be "auto" or a size from 0.75 to 3')


def validate_rotation(v: Any) -> str:
    if v in ROTATIONS:
        return v
    raise ValueError("must be one of " + ", ".join(ROTATIONS))


def validate_text_size(v: Any) -> float:
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 0.75 <= v <= 1.75:
        return round(float(v), 2)
    raise ValueError("must be between 0.75 and 1.75")


# ---------------------------------------------------------------------------
# Reading screens (wlr-randr --json)
# ---------------------------------------------------------------------------
def outputs_from_wlr_randr(data: list[dict]) -> list[dict]:
    out = []
    for o in data or []:
        modes = [{"width": int(m["width"]), "height": int(m["height"]), "refresh": round(float(m.get("refresh", 0)), 2),
                  "preferred": bool(m.get("preferred")), "current": bool(m.get("current"))}
                 for m in o.get("modes", []) if m.get("width") and m.get("height")]
        phys = o.get("physical_size") or {}
        out.append({"name": o.get("name", ""), "description": o.get("description") or " ".join(
                        x for x in (o.get("make"), o.get("model")) if x and x != "Unknown"),
                    "enabled": bool(o.get("enabled", True)), "modes": modes,
                    "mm": [int(phys.get("width") or 0), int(phys.get("height") or 0)],
                    "scale": float(o.get("scale") or 1.0), "transform": str(o.get("transform") or "normal")})
    return out


def primary(outputs: list[dict]) -> dict | None:
    on = [o for o in outputs if o["enabled"] and o["modes"]]
    # a built-in panel (eDP/DSI) is the main screen on laptops and touch panels
    return next((o for o in on if re.match(r"(eDP|DSI|LVDS)", o["name"])), on[0] if on else None)


def auto_mode(o: dict) -> dict:
    pref = [m for m in o["modes"] if m["preferred"]]
    if pref:
        return max(pref, key=lambda m: m["refresh"])
    return max(o["modes"], key=lambda m: (m["width"] * m["height"], m["refresh"]))


def diagonal_inches(o: dict) -> float | None:
    w, h = o["mm"]
    # EDIDs of projectors and some TVs give 0, or an aspect ratio in cm (e.g. 16x9)
    if w < 50 or h < 30:
        return None
    return math.hypot(w, h) / 25.4


def auto_scale(o: dict, mode: dict, portrait: bool = False) -> float:
    w, h = mode["width"], mode["height"]
    if portrait:
        w, h = h, w
    diag = diagonal_inches(o)
    if diag is None or diag >= 30:
        want = h / 1080                      # TV or projector, seen from the sofa: look like 1080p
    else:
        ppi = math.hypot(w, h) / diag
        want = ppi / 120                     # monitors, laptops and touch panels: arm's length
    cap = min(w / MIN_LOGICAL[0], h / MIN_LOGICAL[1])   # keep enough room for the layout
    if portrait:
        want = min(want, math.hypot(w, h) / math.hypot(1920, 1080) * 2) if diag is None or diag >= 30 else want
        cap = min(w / MIN_LOGICAL[1], h / MIN_LOGICAL[0])
    want = min(want, cap)
    return max(1.0, min(3.0, math.floor(want * 4 + 0.5) / 4))


def resolve(outputs: list[dict], resolution: str, scale: Any, rotation: str = "landscape") -> dict | None:
    """What should actually be on the main screen, given the settings."""
    o = primary(outputs)
    if not o:
        return None
    mode = auto_mode(o)
    if resolution != "auto":
        w, h, r = parse_resolution(resolution)
        same = [m for m in o["modes"] if (m["width"], m["height"]) == (w, h)]
        if same:
            mode = min(same, key=lambda m: abs(m["refresh"] - r)) if r else max(same, key=lambda m: m["refresh"])
    portrait = rotation.startswith("portrait")
    s = auto_scale(o, mode, portrait) if scale == "auto" else float(scale)
    w, h = (mode["height"], mode["width"]) if portrait else (mode["width"], mode["height"])
    return {"output": o["name"], "width": mode["width"], "height": mode["height"], "refresh": mode["refresh"], "scale": s,
            "rotation": rotation, "transform": ROTATIONS.get(rotation, "normal"),
            "logical": [round(w / s), round(h / s)], "portrait": portrait}


def wlr_randr_args(target: dict) -> list[str]:
    mode = f"{target['width']}x{target['height']}"
    if target.get("refresh"):
        mode += f"@{target['refresh']:g}Hz"
    return ["wlr-randr", "--output", target["output"], "--mode", mode, "--scale", f"{target['scale']:g}",
            "--transform", target.get("transform", "normal")]


# ---------------------------------------------------------------------------
# cloakd side: requests to the session agent, confirm-or-revert
# ---------------------------------------------------------------------------
class DisplayControl:
    def __init__(self, session_dir: Path):
        self.dir = session_dir

    def outputs(self) -> list[dict]:
        try:
            return json.loads((self.dir / "outputs.json").read_text())
        except (OSError, ValueError):
            return []

    def request(self, resolution: str, scale: Any, previous: dict | None, rotation: str = "landscape") -> str | None:
        """Ask the session to apply the settings. A manual change needs confirming."""
        token = secrets.token_hex(8) if previous else None
        body = {"resolution": resolution, "scale": scale, "rotation": rotation, "token": token, "previous": previous,
                "deadline": time.time() + CONFIRM_SECONDS if token else None}
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = self.dir / "display.json.tmp"
            tmp.write_text(json.dumps(body))
            tmp.replace(self.dir / "display.json")
        except OSError:
            return None
        return token

    def pending(self) -> dict | None:
        try:
            d = json.loads((self.dir / "display.json").read_text())
        except (OSError, ValueError):
            return None
        if d.get("token") and d.get("deadline", 0) > time.time() and not (self.dir / f"confirmed-{d['token']}").exists():
            return {"token": d["token"], "seconds_left": max(0, round(d["deadline"] - time.time())), "previous": d["previous"]}
        return None

    def revert_now(self, token: str) -> bool:
        """"Go back" pressed: let the session undo it on its next look, without waiting."""
        p = self.pending()
        if not p or not secrets.compare_digest(p["token"], token):
            return False
        d = json.loads((self.dir / "display.json").read_text())
        d["deadline"] = 0
        (self.dir / "display.json").write_text(json.dumps(d))
        return True

    def confirm(self, token: str) -> bool:
        p = self.pending()
        if not p or not secrets.compare_digest(p["token"], token):
            return False
        (self.dir / f"confirmed-{token}").write_text("1")
        return True


# ---------------------------------------------------------------------------
# Session agent side
# ---------------------------------------------------------------------------
class DisplayAgent:
    """Polled by the session agent's loop. `run` executes a command list and returns
    (returncode, stdout); injected so tests can play the screen."""

    def __init__(self, session_dir: Path, run):
        self.dir, self.run = session_dir, run
        self.applied: dict | None = None     # (settings) last applied
        self.reverted: set[str] = set()

    def read_outputs(self) -> list[dict]:
        rc, out = self.run(["wlr-randr", "--json"])
        if rc != 0:
            return []
        try:
            outs = outputs_from_wlr_randr(json.loads(out))
        except ValueError:
            return []
        try:
            (self.dir / "outputs.json").write_text(json.dumps(outs))
        except OSError:
            pass
        return outs

    def apply(self, outputs: list[dict], resolution: str, scale: Any, rotation: str = "landscape") -> bool:
        t = resolve(outputs, resolution, scale, rotation)
        if not t:
            return False
        cur = primary(outputs)
        now = next((m for m in cur["modes"] if m["current"]), None)
        if now and (now["width"], now["height"]) == (t["width"], t["height"]) and abs(now["refresh"] - t["refresh"]) < 0.5 \
                and abs(cur["scale"] - t["scale"]) < 0.01 and cur.get("transform", "normal") == t["transform"]:
            return True
        return self.run(wlr_randr_args(t))[0] == 0

    def tick(self) -> None:
        outputs = self.read_outputs()
        if not outputs:
            return
        try:
            want = json.loads((self.dir / "display.json").read_text())
        except (OSError, ValueError):
            want = {"resolution": "auto", "scale": "auto"}
        tok = want.get("token")
        if tok and tok not in self.reverted and time.time() > want.get("deadline", 0) \
                and not (self.dir / f"confirmed-{tok}").exists():
            prev = want.get("previous") or {"resolution": "auto", "scale": "auto", "rotation": "landscape"}
            self.apply(outputs, prev["resolution"], prev["scale"], prev.get("rotation", "landscape"))
            self.reverted.add(tok)
            (self.dir / f"reverted-{tok}").write_text(json.dumps(prev))
            self.applied = prev
            return
        if tok in self.reverted:
            return
        key = {"resolution": want.get("resolution", "auto"), "scale": want.get("scale", "auto"), "rotation": want.get("rotation", "landscape"),
               "screen": [(o["name"], len(o["modes"])) for o in outputs]}   # re-run when a screen is plugged in
        if key != self.applied:
            if self.apply(outputs, key["resolution"], key["scale"], key["rotation"]):
                self.applied = key
