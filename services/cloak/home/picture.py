"""The 3D picture of the downstairs on the home screen's Live Home widget.

The home screen can't draw the 3D house itself. So the 3D page (liveview/picture.js), opened
out of sight in this device's own browser, takes a few stills of the lowest floor: by day, at
night, and for each lamp just the light it gives. The widget lays them over each other, so
lamps come on and go off, and people move, as they happen, and nothing 3D has to run.

New stills are taken when the house file, the lamps or where they are changes. They are kept
with the house file, on this device only.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import logging
import secrets
import shutil
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image

log = logging.getLogger("cloak.live")
VERSION = 2                   # change this when the stills should look different
MAX_UPLOAD = 48 << 20
MAX_SIDE = 2400
SETTLE = 8                    # seconds without changes before taking them
PATIENCE = 120                # seconds a browser gets
Image.MAX_IMAGE_PIXELS = 24_000_000


class PictureError(Exception):
    pass


def _png(v: Any) -> bytes:
    try:
        data = base64.b64decode(str(v).partition("base64,")[2], validate=True)
        im = Image.open(io.BytesIO(data))
        if im.format != "PNG" or max(im.size) > MAX_SIDE:
            raise PictureError("That isn't a picture CLOAK can use")
        im.load()
    except (binascii.Error, OSError, ValueError, Image.DecompressionBombError) as e:
        raise PictureError("That isn't a picture CLOAK can use") from e
    return data


def _grid(v: Any) -> list[float]:
    """Three by three numbers that turn a place on the floor into a place in the picture."""
    if not isinstance(v, list) or len(v) != 9 or not all(isinstance(x, (int, float)) and abs(x) < 1e6 for x in v):
        raise PictureError("The picture has no measurements")
    return [float(x) for x in v]


@lru_cache(maxsize=32)
def _tinted(path: str, _when: int, colour: str) -> bytes:
    im = Image.open(path).convert("RGBA")
    *rgb, a = im.split()
    want = [int(colour[i:i + 2], 16) for i in (0, 2, 4)]
    out = Image.merge("RGBA", [c.point([v * w // 255 for v in range(256)]) for c, w in zip(rgb, want, strict=True)] + [a])
    b = io.BytesIO()
    out.save(b, "PNG", compress_level=1)
    return b.getvalue()


class Picture:
    def __init__(self, folder: Path):
        self.dir = folder
        self.code, self.until = "", 0.0                  # the job a browser is working on
        self.making = ""
        self.seen: tuple[str, float] = ("", 0.0)
        self.fails, self.next = 0, 0.0
        self.meta: dict = {}
        try:
            self.meta = json.loads((self.dir / "about.json").read_text())
        except (OSError, ValueError):
            pass

    @staticmethod
    def key(rev: str, lights: list[dict], places: dict) -> str:
        what = [VERSION, rev, sorted([d["id"], d.get("room") or "", places.get(d["id"]) or 0] for d in lights)]
        return hashlib.sha256(json.dumps(what, sort_keys=True).encode()).hexdigest()[:16]

    def due(self, key: str, now: float | None = None) -> bool:
        """Should a browser take new ones now?"""
        now = time.time() if now is None else now
        if self.meta.get("key") == key or self.code and now < self.until:
            return False
        if self.code:                                     # the last one never came back
            self.code, self.fails = "", self.fails + 1
            self.next = now + min(3600, 60 * 2 ** self.fails)
            log.warning("no picture of the house came back (%d)", self.fails)
        if self.seen[0] != key:
            self.seen = (key, now)
            if self.making != key:
                self.fails, self.next = 0, 0.0
        return now >= self.next and now - self.seen[1] >= (SETTLE if self.meta else 0)

    def begin(self, key: str) -> str:
        self.code, self.making, self.until = secrets.token_urlsafe(24), key, time.time() + PATIENCE
        return self.code

    def save(self, code: str, d: dict) -> None:
        if not self.code or not secrets.compare_digest(code, self.code):
            raise PictureError("Nobody asked for that picture")
        lamps = d.get("lamps")
        if not isinstance(lamps, dict) or len(lamps) > 80:
            raise PictureError("That isn't a picture CLOAK can use")
        meta = {"key": self.making, "floor": str(d.get("floor"))[:21], "aspect": max(.2, min(8.0, float(d.get("aspect") or 1))),
                "ground": _grid(d.get("ground")), "head": _grid(d.get("head")),
                "lamps": {str(k)[:120]: i for i, k in enumerate(lamps)}}
        files = {"day.png": _png(d.get("day")), "night.png": _png(d.get("night")), **{f"lamp{i}.png": _png(v) for i, v in enumerate(lamps.values())}}
        new = self.dir.with_name(self.dir.name + ".new")
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir(parents=True, mode=0o700)
        for name, data in files.items():
            (new / name).write_bytes(data)
        (new / "about.json").write_text(json.dumps(meta))
        shutil.rmtree(self.dir, ignore_errors=True)
        new.replace(self.dir)
        self.meta, self.code, self.fails = meta, "", 0

    def forget(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)
        self.meta, self.code = {}, ""

    def read(self, name: str, colour: str = "") -> bytes:
        f = self.dir / f"{name}.png"
        try:
            return _tinted(str(f), f.stat().st_mtime_ns, colour) if colour else f.read_bytes()
        except OSError as e:
            raise LookupError("No such picture") from e
