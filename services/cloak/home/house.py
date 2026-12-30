"""The house file (.cloakhouse): the floor plan and 3D shapes behind Live Home.

It describes the inside of someone's home, so it is never part of CLOAK, its updates or
its repository. The owner adds it on the device and it stays there. The file is gzipped
JSON: floors with walls, rooms and wall spots in feet (x to the right, y up the plan), and
the shapes to draw as a GLB. Nothing in it is ever run as code.
"""
from __future__ import annotations

import base64
import json
import math
import re
import struct
import zlib

MAX_FILE, MAX_OPEN = 40 << 20, 160 << 20
IDENT = re.compile(r"[a-z][a-z0-9-]{0,20}")


class HouseError(ValueError):
    pass


def _num(v, lo=-500.0, hi=500.0) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise HouseError("That house file has a measurement that makes no sense.")
    return float(v)


def _nums(v, n: int) -> list[float]:
    if not isinstance(v, list) or len(v) != n:
        raise HouseError("That house file is damaged.")
    return [_num(x) for x in v]


def _text(v, n=60) -> str:
    if not isinstance(v, str) or not v.strip() or len(v) > n:
        raise HouseError("That house file has a name that is empty or too long.")
    return v.strip()


def _list(v, most: int) -> list:
    if not isinstance(v, list) or len(v) > most:
        raise HouseError("That house file is damaged.")
    return v


def _poly(v) -> list[list[float]]:
    out = [_nums(p, 2) for p in _list(v, 400)]
    if len(out) < 3:
        raise HouseError("That house file has a room without a shape.")
    return out


def _wall(w) -> dict:
    ops = [{"kind": _text(o.get("kind"), 12), "from": _num(o.get("from")), "to": _num(o.get("to")),
            "sill": _num(o.get("sill", 0)), "head": _num(o.get("head", 2))} for o in _list(w.get("ops", []), 40)]
    return {**{k: _num(w.get(k)) for k in ("x0", "y0", "x1", "y1")}, "h": _num(w.get("h", 2.7), 0, 30), "ops": ops}


def _room(r) -> dict:
    out = {"name": _text(r.get("name"), 40), "label": _nums(r.get("label"), 2),
           "parts": [_poly(p) for p in _list(r.get("parts"), 20)], "small": bool(r.get("small"))}
    if r.get("area"):
        out["area"] = _num(r["area"], 0, 100000)
    return out


def _floor(f) -> dict:
    if not isinstance(f, dict) or not IDENT.fullmatch(str(f.get("id"))):
        raise HouseError("That house file is damaged.")
    return {"id": f["id"], "name": _text(f.get("name"), 30), "height": _num(f.get("height", 0), -20, 60),
            "outline": _poly(f.get("outline")), "walls": [_wall(w) for w in _list(f.get("walls"), 1500)],
            "rooms": [_room(r) for r in _list(f.get("rooms"), 120)],
            "solid": [_nums(r, 4) for r in _list(f.get("solid", []), 300)],
            "low": [_nums(r, 4) for r in _list(f.get("low", []), 300)],
            "doors": [_nums(r, 2) for r in _list(f.get("doors", []), 40)],
            "spots": [{"x": _num(s.get("x")), "y": _num(s.get("y")), "turn": _num(s.get("turn")),
                       "room": _text(s.get("room"), 40), "where": str(s.get("where", ""))[:200]}
                      for s in _list(f.get("spots", []), 60)]}


def _check_glb(b: bytes) -> None:
    if len(b) < 20 or b[:4] != b"glTF" or struct.unpack("<I", b[8:12])[0] != len(b):
        raise HouseError("The 3D shapes in that house file are damaged.")
    n, kind = struct.unpack("<II", b[12:20])
    if kind != 0x4E4F534A or n > len(b):
        raise HouseError("The 3D shapes in that house file are damaged.")
    try:
        doc = json.loads(b[20:20 + n])
    except ValueError:
        raise HouseError("The 3D shapes in that house file are damaged.") from None
    for part in (*doc.get("buffers", []), *doc.get("images", [])):
        if "uri" in part:                       # everything must be inside the file: nothing to fetch
            raise HouseError("That house file points outside itself, so CLOAK won't use it.")


def read(data: bytes) -> dict:
    """The checked contents of a house file. Raises HouseError in words for the person adding it."""
    if len(data) > MAX_FILE:
        raise HouseError("That file is too big to be a house file.")
    if data[:2] == b"\x1f\x8b":
        z = zlib.decompressobj(31)
        try:
            raw = z.decompress(data, MAX_OPEN)
        except zlib.error:
            raise HouseError("That file is damaged. Try copying it again.") from None
        if not z.eof:
            raise HouseError("That file is damaged or cut short. Try copying it again.")
        data = raw
    try:
        d = json.loads(data)
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise HouseError("That isn't a house file. Its name should end in .cloakhouse.") from None
    if not isinstance(d, dict) or d.get("format") != "cloak-house":
        raise HouseError("That isn't a house file. Its name should end in .cloakhouse.")
    if d.get("version") != 1:
        raise HouseError("That house file is for a newer CLOAK. Update CLOAK first.")
    try:
        floors = [_floor(f) for f in _list(d.get("floors"), 6)]
        if not floors or len({f["id"] for f in floors}) != len(floors):
            raise HouseError("That house file has no floors.")
        glb = str(d.get("glb", ""))
        _check_glb(base64.b64decode(glb, validate=True))
        return {"format": "cloak-house", "version": 1, "name": _text(d.get("name", "Home"), 40), "turn": _num(d.get("turn", 0), -360, 360),
                "front": str(d.get("front", ""))[:40], "floors": floors, "glb": glb}
    except (AttributeError, TypeError, KeyError, struct.error) as e:
        raise HouseError("That house file is damaged.") from e
    except ValueError as e:
        raise e if isinstance(e, HouseError) else HouseError("That house file is damaged.") from e


# --- geometry ------------------------------------------------------------------------------
def inside(x: float, y: float, poly: list[list[float]]) -> bool:
    hit, j = False, len(poly) - 1
    for i, (px, py) in enumerate(poly):
        qx, qy = poly[j]
        if (py > y) != (qy > y) and x < (qx - px) * (y - py) / (qy - py) + px:
            hit = not hit
        j = i
    return hit


def room_at(floor: dict, x: float, y: float, reach: float = 0.0) -> str | None:
    """The room a point is in, or the nearest one within `reach` feet (in a doorway, against a wall)."""
    for r in floor["rooms"]:
        if any(inside(x, y, p) for p in r["parts"]):
            return r["name"]
    best = None
    for r in floor["rooms"] if reach else ():
        for p in r["parts"]:
            j = len(p) - 1
            for i, (ax, ay) in enumerate(p):
                bx, by = p[j]
                j = i
                ex, ey = bx - ax, by - ay
                t = max(0.0, min(1.0, ((x - ax) * ex + (y - ay) * ey) / ((ex * ex + ey * ey) or 1)))
                d = math.hypot(ax + t * ex - x, ay + t * ey - y)
                if d <= reach and (best is None or d < best[0]):
                    best = (d, r["name"])
    return best[1] if best else None
