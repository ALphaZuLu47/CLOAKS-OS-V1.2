"""/api/v1/live: Live Home, the 3D overview of what is going on in the house.

This module gathers everything the 3D view (cloak/liveview) shows:

* the house file (home/house.py): added by the owner, kept only on this device;
* where each device, camera and radar module is on the plan;
* people, from the CLOAK radar modules on the home network (home/presence.py);
* cameras: a picture address on the home network, and names or things recognised by
  Frigate on this device. CLOAK does no recognition of its own;
* what happened: a week of events and, if the owner keeps it on, a day of movement for the
  replay. Nothing leaves the device;
* the watch: Night tells you about doors, Away about doors, movement and people.

Where people are, the replay and the cameras are for owners and adults (home:locks), not
for children's or guests' sign-ins.
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import ipaddress
import json
import logging
import os
import re
import secrets
import struct
import time
import zlib
from collections import deque
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from ..common.auth import AuthError, Principal
from ..core import Core, get_core, is_local_request, require
from ..home.house import HouseError, read
from ..home.picture import MAX_UPLOAD, PATIENCE, Picture, PictureError
from ..home.presence import Presence

log = logging.getLogger("cloak.live")

MIGRATIONS = [
    """
    CREATE TABLE live_places (
        id TEXT PRIMARY KEY,
        floor TEXT NOT NULL,
        x REAL NOT NULL,
        y REAL NOT NULL,
        h REAL NOT NULL
    );
    CREATE TABLE live_cameras (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        detector TEXT NOT NULL DEFAULT '',
        floor TEXT,
        x REAL,
        y REAL,
        h REAL,
        turn REAL NOT NULL DEFAULT 0,
        fov REAL NOT NULL DEFAULT 80
    );
    CREATE TABLE live_modules (id TEXT PRIMARY KEY, floor TEXT NOT NULL);
    CREATE TABLE live_events (
        id INTEGER PRIMARY KEY,
        ts REAL NOT NULL,
        kind TEXT NOT NULL,
        text TEXT NOT NULL,
        room TEXT,
        meta TEXT NOT NULL DEFAULT '{}'
    );
    CREATE INDEX live_events_ts ON live_events (ts);
    CREATE TABLE live_tracks (start INTEGER PRIMARY KEY, data BLOB NOT NULL)
    """,
    # What people said about a radar module: its place, whether CLOAK may work out which way it points, when it
    # was told to start over (what it saw before that doesn't count), and whether it was removed.
    """
    ALTER TABLE live_modules ADD COLUMN pose TEXT;
    ALTER TABLE live_modules ADD COLUMN auto INTEGER NOT NULL DEFAULT 1;
    ALTER TABLE live_modules ADD COLUMN fresh INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE live_modules ADD COLUMN reset_at REAL NOT NULL DEFAULT 0;
    ALTER TABLE live_modules ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0
    """
]

MODES = {"home": "Home", "night": "Night", "away": "Away"}
PRIVATE = {"person", "camera"}                       # events only owners and adults see
KEEP_EVENTS, KEEP_TRACKS = 7 * 86400, 86400
FAST, SLOW = 0.2, 1.0                                # seconds between radar readings: someone watching, or not
LEAVE_TIME, REPEAT = 60, 300                         # time to get out after choosing Away; quiet between alerts of a kind
TICKET_TTL = 60
SESSION_SCOPES = {"home:read", "home:control", "home:locks", "home:admin", "weather:read", "system:read", "notify:read"}
MODULE_ID = re.compile(r"[0-9A-F]{4}")
SILENT = 10**9                                       # the age of a module that hasn't answered since CLOAK started
RADAR_NAME = "cloak-radar.local"
MAX_FRAME = 6 << 20


class LiveError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _own_test_house() -> bool:
    return os.environ.get("CLOAK_HOME_DEMO") == "1"          # development only: pretend modules on this machine


def home_address(host: str | None) -> str:
    """Only something on the home network, never this device or the internet."""
    try:
        ip = ipaddress.ip_address(host or "")
    except ValueError:
        raise LiveError("Use the address of something on your home network, like 192.168.1.40") from None
    if ip.is_loopback and _own_test_house():
        return str(ip)
    if not ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        raise LiveError("Only things on your home network can be used here")
    return str(ip)


def camera_url(url: str) -> str:
    u = urlparse(url.strip())
    if u.scheme not in ("http", "https") or len(url) > 500:
        raise LiveError("A camera's picture address starts with http:// (CLOAK can't show rtsp:// streams directly)")
    frigate = u.hostname in ("127.0.0.1", "localhost") and u.port == 5000 and re.fullmatch(r"/api/[\w-]+/latest\.(jpg|webp)", u.path)
    if not frigate:                                         # Frigate on this device is the one local address allowed
        home_address(u.hostname)
    return url.strip()


def module_from(m: Any, said: dict[str, dict], first: str) -> dict | None:
    """One module out of a radar's /all answer, checked: it came over the network."""
    try:
        mid = str(m["id"])
        if not MODULE_ID.fullmatch(mid):
            return None
        p, known = m.get("pose"), said.get(mid, {})
        pose = {"x": int(p[0]) / 100, "y": int(p[1]) / 100, "turn": int(p[2]) / 10, "flip": bool(p[3])} if p else None
        checked = m["checked"] is True
        if known.get("fresh"):                      # told to start over: where it thinks it is no longer counts
            pose, checked = None, False
        elif known.get("pose"):                     # somebody said where it is, and that goes before anything else
            pose, checked = json.loads(known["pose"]), True
        return {"id": mid, "floor": known.get("floor", first), "fixed": bool(pose and known.get("pose")), "auto": bool(known.get("auto", 1)), "age": int(m["age"]), "up": int(m.get("up", 0)),
                "rssi": int(m.get("rssi", 0)), "total": int(m["total"]), "good": int(m["good"]), "c4": int(m.get("c4", 0)),
                "seen": int(m["seen"]), "checked": checked, "pose": pose,
                "t": [[int(v) for v in t[:3]] for t in m["t"][:3]]}
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def module_ok(m: dict) -> bool:
    return m["age"] <= 4000 and m["good"] > 0 and m["seen"] <= 3000


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""


def _n(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


class Live:
    def __init__(self, core: Core):
        self.core = core
        core.storage.migrate("live", MIGRATIONS)
        self.file = core.config.data_dir / "live" / "house.cloakhouse"
        self.house: dict | None = None
        self.rev = ""
        self.presence = Presence()
        self.modules: list[dict] = []
        self.heard: list = []                       # the modules' own last answer, before what people said about them
        self.clock = (0, 0.0)                       # how long the module that answers has been on, and when it said so
        self.radar_ip: str | None = None
        self.radar_heard = 0.0
        self.watchers: set[asyncio.Queue] = set()
        self.picture = Picture(core.config.data_dir / "live" / "picture")
        self.tickets: dict[str, tuple[int, set[str], float, str]] = {}
        self.commands: dict[str, tuple[str, float]] = {}      # device -> who last changed it, when
        self.alerted: dict[str, float] = {}
        self.mode_since = 0.0
        self.buffer: list = []                                # movement not yet written down
        self.buffer_from = 0
        self.last_sample: tuple[float, Any] = (0.0, None)
        self.cam_seen: dict[int, float] = {}                  # camera -> last good picture
        self.cam_bad: dict[int, str] = {}
        self.wake = asyncio.Event()
        self.load()

    # ------------------------------------------------------------------
    # The house
    # ------------------------------------------------------------------
    def load(self) -> None:
        self.house, self.rev = None, ""
        try:
            data = self.file.read_bytes()
            self.house, self.rev = read(data), hashlib.sha256(data).hexdigest()[:16]
        except FileNotFoundError:
            pass
        except (OSError, HouseError) as e:
            log.warning("the house file can't be used: %s", e)
        if self.house:
            self.house = {**self.house, "glb": ""}            # the shapes are only for the screen: read from disk when asked
        self.presence = Presence(self.house)
        self.shape()

    def save_house(self, data: bytes) -> dict:
        house = read(data)
        clean = gzip.compress(json.dumps(house, separators=(",", ":")).encode(), 6, mtime=0)
        self.file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.file.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(clean)
        tmp.replace(self.file)
        self.load()
        ids = [f["id"] for f in house["floors"]]
        marks = ",".join("?" * len(ids))
        self.core.storage.execute(f"DELETE FROM live_places WHERE floor NOT IN ({marks})", tuple(ids))
        self.core.storage.execute(f"DELETE FROM live_modules WHERE floor NOT IN ({marks})", tuple(ids))
        self.core.bus.publish("live.house", {"rev": self.rev})
        return {"rev": self.rev, "floors": [f["name"] for f in house["floors"]],
                "rooms": sum(not r["small"] for f in house["floors"] for r in f["rooms"])}

    def remove_house(self) -> None:
        self.file.unlink(missing_ok=True)
        self.picture.forget()
        self.load()
        self.core.bus.publish("live.house", {"rev": ""})

    def take_dropped(self) -> None:
        """A house file put on the USB stick from another computer (cloak-keydrop hands it over)."""
        f = self.core.config.data_dir / "house.incoming"
        if not f.is_file():
            return
        try:
            out = self.save_house(f.read_bytes())
            self.core.modules["notify"].create("live", "Your house is in Live Home",
                                               f"{_join(out['floors'])}, {_n(out['rooms'], 'room')}. Open Live Home to see it.")
        except (HouseError, OSError) as e:
            self.core.modules["notify"].create("live", "The house file on the USB stick couldn't be used", str(e))
        finally:
            f.unlink(missing_ok=True)

    def add_rooms(self) -> int:
        """Make a CLOAK room for each room in the house file, so devices can be put in them."""
        home, n = self.core.modules["home"], 0
        have = {r["name"].lower() for r in home.rooms()}
        for f in (self.house or {}).get("floors", []):
            for r in f["rooms"]:
                if not r["small"] and r["name"].lower() not in have:
                    home.add_room(r["name"])
                    have.add(r["name"].lower())
                    n += 1
        return n

    def _floor_id(self, fid: str) -> str:
        if not any(f["id"] == fid for f in (self.house or {}).get("floors", [])):
            raise LiveError("That floor isn't in your house file", 404)
        return fid

    # ------------------------------------------------------------------
    # Where things are
    # ------------------------------------------------------------------
    def places(self) -> dict[str, dict]:
        return {r["id"]: {k: r[k] for k in ("floor", "x", "y", "h")} for r in self.core.storage.query("SELECT * FROM live_places")}

    def place(self, did: str, floor: str, x: float, y: float, h: float) -> dict:
        if not self.core.modules["home"].has(did):
            raise LiveError("No such device", 404)
        self._floor_id(floor)
        self.core.storage.execute("INSERT INTO live_places (id, floor, x, y, h) VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                                  "floor=excluded.floor, x=excluded.x, y=excluded.y, h=excluded.h", (did, floor, x, y, h))
        out = {"id": did, "floor": floor, "x": x, "y": y, "h": h}
        self.core.bus.publish("live.place", out)
        return out

    def unplace(self, did: str) -> None:
        self.core.storage.execute("DELETE FROM live_places WHERE id=?", (did,))
        self.core.bus.publish("live.place", {"id": did, "floor": None})

    # ------------------------------------------------------------------
    # What happened
    # ------------------------------------------------------------------
    def note(self, kind: str, text: str, room: str | None = None, meta: dict | None = None, ts: float | None = None) -> dict:
        ts = ts or time.time()
        eid = self.core.storage.execute("INSERT INTO live_events (ts, kind, text, room, meta) VALUES (?,?,?,?,?)",
                                        (ts, kind, text, room, json.dumps(meta or {})))
        ev = {"id": eid, "ts": ts, "kind": kind, "text": text, "room": room, "meta": meta or {}}
        self.core.bus.publish("live.event", ev)
        return ev

    def events(self, since: float, private: bool, most: int = 3000) -> list[dict]:
        rows = self.core.storage.query("SELECT * FROM live_events WHERE ts>=? ORDER BY id DESC LIMIT ?", (since, most))
        return [{**r, "meta": json.loads(r["meta"])} for r in reversed(rows) if private or r["kind"] not in PRIVATE]

    def sample(self, now: float) -> None:
        """Remember where people were, every two seconds while anyone is moving. Written once a minute."""
        if not self.core.modules["settings"].get("live.history"):
            self.buffer.clear()
            return
        floors = [f["id"] for f in (self.house or {}).get("floors", [])]
        spots = [[p.id, floors.index(p.floor), round(p.x, 1), round(p.y, 1), int(p.quiet)] for p in self.presence.known() if p.floor in floors]
        if now - self.last_sample[0] >= 2 and spots != (self.last_sample[1] or []):
            self.last_sample = (now, spots)
            if not self.buffer:
                self.buffer_from = int(now)
            self.buffer.append([round(now), spots])
        if self.buffer and now - self.buffer_from > 60:
            self.flush()

    def flush(self) -> None:
        if self.buffer:
            self.core.storage.execute("INSERT OR REPLACE INTO live_tracks (start, data) VALUES (?,?)",
                                      (self.buffer_from, zlib.compress(json.dumps(self.buffer, separators=(",", ":")).encode())))
            self.buffer = []

    def tracks(self, since: float) -> list:
        out = []
        for r in self.core.storage.query("SELECT data FROM live_tracks WHERE start>=? ORDER BY start", (int(since) - 120,)):
            out += json.loads(zlib.decompress(r["data"]))
        return [s for s in out + self.buffer if s[0] >= since]

    def forget(self) -> None:
        self.buffer = []
        self.core.storage.execute("DELETE FROM live_tracks")
        self.core.storage.execute("DELETE FROM live_events")
        self.core.bus.publish("live.forgotten", {})

    def tidy(self, now: float) -> None:
        self.core.storage.execute("DELETE FROM live_events WHERE ts<?", (now - KEEP_EVENTS,))
        self.core.storage.execute("DELETE FROM live_tracks WHERE start<?", (int(now - KEEP_TRACKS),))
        if not self.core.modules["settings"].get("live.history"):
            self.core.storage.execute("DELETE FROM live_tracks")
        self.tickets = {k: v for k, v in self.tickets.items() if v[2] > now}

    # ------------------------------------------------------------------
    # The watch: Home, Night, Away
    # ------------------------------------------------------------------
    @property
    def mode(self) -> str:
        return self.core.modules["settings"].get("live.mode")

    def set_mode(self, mode: str, p: Principal) -> dict:
        if mode not in MODES:
            raise LiveError("Choose Home, Night or Away")
        if mode != self.mode:
            self.core.modules["settings"].set("live.mode", mode, p)
            self.mode_since = time.time()
            self.alerted.clear()
            self.note("mode", f"{p.name} set the house to {MODES[mode]}", meta={"mode": mode})
        self.core.bus.publish("live.mode", {"mode": mode, "since": self.mode_since})
        return {"mode": mode, "since": self.mode_since}

    def alarm(self, key: str, title: str, body: str, modes: tuple[str, ...]) -> bool:
        """Tell the household, here and on their phones, unless they were just told the same thing."""
        now = time.time()
        if self.mode not in modes or (self.mode == "away" and now - self.mode_since < LEAVE_TIME) or now - self.alerted.get(key, 0) < REPEAT:
            return False
        self.alerted[key] = now
        self.core.modules["notify"].create("live", title, body, priority="high")
        return True

    def device_changed(self, d: dict) -> None:
        """A line for the timeline, and an alert if the house is being watched."""
        dev = self.core.modules["home"].get(d["id"])
        if not dev:
            return
        name, room, now = dev["name"], dev["room"], time.time()
        who, at = self.commands.get(d["id"], ("", 0.0))
        by = f" by {who}" if now - at < 8 and who else ""
        for c, v in d.get("fresh", {}).items():
            meta = {"id": d["id"], "cap": c, "value": v, "was": d["was"].get(c)}
            if c == "power":
                self.note("light" if dev["kind"] == "light" else "device", f"{name} turned {'on' if v else 'off'}{by}", room, meta)
            elif c == "lock":
                self.note("lock", f"{name} {'locked' if v == 'locked' else 'unlocked'}{by}", room, meta)
                if v != "locked":
                    self.alarm(f"lock:{d['id']}", f"{name} was unlocked", f"The house is set to {MODES[self.mode]}.", ("away", "night"))
            elif c == "contact":
                self.note("door", f"{name} {'opened' if v else 'closed'}", room, meta)
                if v:
                    self.alarm(f"open:{d['id']}", f"{name} just opened", f"The house is set to {MODES[self.mode]}.", ("away", "night"))
            elif c == "position" and (v == 0) != (d["was"].get(c) == 0):
                self.note("door" if "garage" in name.lower() else "device", f"{name} {'closed' if v == 0 else 'opened'}{by}", room, meta)
                if v and re.search(r"garage|gate|door", name, re.I):
                    self.alarm(f"open:{d['id']}", f"{name} just opened", f"The house is set to {MODES[self.mode]}.", ("away", "night"))
            elif c == "motion" and v:
                self.note("motion", f"Movement: {name}", room, meta)
                self.alarm("motion", "Movement in the house", f"{name}{f' ({room})' if room else ''} saw movement while the house is set to Away.", ("away",))
            elif c in ("leak", "smoke"):
                self.note("danger" if v else "device", f"{name}: {'water found' if c == 'leak' else 'smoke'}" if v else f"{name}: all clear", room, meta)
                if v:                                       # phones are told by phones.py already; this is for the screen
                    self.core.bus.publish("live.danger", {"id": d["id"], "what": c, "room": room, "name": name})

    # ------------------------------------------------------------------
    # Radar modules on the home network
    # ------------------------------------------------------------------
    async def find_radar(self) -> str | None:
        """The address of the module that answers for all of them, from its name on the home network."""
        said = self.core.modules["settings"].get("live.radar_address")
        if said:
            return said
        try:
            from zeroconf import AddressResolverIPv4
            from zeroconf.asyncio import AsyncZeroconf
            z = AsyncZeroconf()
            try:
                r = AddressResolverIPv4(RADAR_NAME + ".")
                if await r.async_request(z.zeroconf, 3000):
                    return home_address(str(r.ip_addresses_by_version(_v4())[0]))
            finally:
                await z.async_close()
        except (ImportError, OSError, LiveError, IndexError, asyncio.TimeoutError):
            pass
        return None

    async def ask_radar(self, method: str, path: str, **kw) -> httpx.Response:
        if not self.radar_ip:
            raise LiveError("No radar module is connected right now", 503)
        try:
            r = await self.core.http.request(method, f"http://{self.radar_ip}{path}", timeout=2.5, **kw)
        except httpx.HTTPError as e:
            raise LiveError("The radar modules didn't answer", 502) from e
        if r.status_code != 200 or len(r.content) > 200_000:
            raise LiveError("The radar modules didn't answer properly", 502)
        return r

    def said(self) -> dict[str, dict]:
        """What people said about each module."""
        return {r["id"]: dict(r) for r in self.core.storage.query("SELECT * FROM live_modules")}

    def shape(self) -> None:
        """The modules as Live Home shows them: their own answer, and what people said about them."""
        said, first = self.said(), self.house["floors"][0]["id"] if self.house else ""
        mods = [m for m in (module_from(x, said, first) for x in self.heard) if m]
        # one that has its place in the house stays on the list while it has no power
        silent = {"age": SILENT, "up": 0, "rssi": 0, "total": 0, "good": 0, "c4": 0, "seen": SILENT, "checked": False, "pose": None, "t": []}
        mods += [m for r in said.values() if r["pose"] and r["id"] not in {m["id"] for m in mods} and (m := module_from({**silent, "id": r["id"]}, said, first))]
        self.modules = [m for m in mods if not said.get(m["id"], {}).get("hidden")]

    def say_module(self, mid: str, **ch) -> dict:
        """Write down something about a module and show it everywhere at once."""
        first = self.house["floors"][0]["id"] if self.house else ""
        floor = next((m["floor"] for m in self.modules if m["id"] == mid), first)
        self.core.storage.execute("INSERT INTO live_modules (id, floor) VALUES (?,?) ON CONFLICT(id) DO NOTHING", (mid, floor))
        self.core.storage.execute(f"UPDATE live_modules SET {', '.join(k + '=?' for k in ch)} WHERE id=?", (*ch.values(), mid))
        ages, was = {m["id"]: m["age"] for m in self.modules}, next((m for m in self.modules if m["id"] == mid), {})
        self.shape()
        now = next((m for m in self.modules if m["id"] == mid), {})
        if was.get("pose") and (was["pose"], was["floor"]) != (now.get("pose"), now.get("floor")):
            self.presence.people = [p for p in self.presence.people if p.floor != was["floor"]]      # seen from the wrong spot
        for m in self.modules:
            m["age"] = ages.get(m["id"], m["age"])
        self.tell("people", self.people_out())
        return self.people_out()

    def trail_since(self, mid: str, data: bytes) -> bytes:
        """What a module saw, without anything from before it was told to start over. Steps are numbered in fifths of a
        second since the answering module was switched on."""
        at = self.said().get(mid, {}).get("reset_at") or 0
        up, when = self.clock
        cut = (up - (when - at)) * 5
        if not at or cut <= 0:
            return data
        return b"".join(data[i:i + 8] for i in range(0, len(data) - 7, 8) if struct.unpack_from("<I", data, i)[0] >= cut)

    def take_readings(self, mods: list, now: float) -> None:
        before = {m["id"]: module_ok(m) for m in self.modules}
        self.heard = mods[:64]
        try:
            self.clock = (int(mods[0]["up"]), now)
        except (IndexError, KeyError, TypeError, ValueError):
            pass
        self.shape()
        self.radar_heard = now
        for m in self.modules:
            ok = module_ok(m)
            if m["id"] in before and before[m["id"]] != ok:
                self.note("module", f"Radar {m['id']} {'is back' if ok else 'stopped answering'}", meta={"module": m["id"]})
        for what, p, was in self.presence.update(self.modules, now):
            who, meta = p.name or "Someone", {"person": p.id, "floor": p.floor}
            if what == "arrived":
                self.note("person", f"{who} is in the {p.room}", p.room, meta)
                self.alarm("person", "Someone is in the house", f"The radar saw someone in the {p.room} while the house is set to Away.", ("away",))
            elif what == "moved":
                self.note("person", f"{who} went from the {was} to the {p.room}", p.room, meta)
            elif what == "left" and not p.quiet:
                self.note("person", f"{who} left by the {p.room}", p.room, meta)
        self.sample(now)

    async def run_radar(self) -> None:
        looked, wait = 0.0, 15.0
        while True:
            now = time.time()
            if not self.radar_ip and now - looked > wait:
                looked = now
                self.radar_ip = await self.find_radar()
                wait = 15.0 if self.radar_ip or self.watchers else min(wait * 1.5, 120.0)
            if self.radar_ip:
                try:
                    d = (await self.ask_radar("GET", "/all")).json()
                    self.take_readings(d["mods"], time.time())
                    self.tell("people", self.people_out())
                except (LiveError, ValueError, KeyError, TypeError):
                    for m in self.modules:
                        m["age"] += 1000
                    if time.time() - self.radar_heard > 12:
                        self.radar_ip, looked = None, 0.0
                        self.presence.update([], time.time())
                        self.tell("people", self.people_out())
                    await asyncio.sleep(1)
            await asyncio.sleep(FAST if self.watchers and self.radar_ip else SLOW)

    def people_out(self) -> dict:
        return {"people": [p.out() for p in self.presence.known()], "modules": self.modules, "connected": bool(self.radar_ip and self.modules),
                "removed": [r["id"] for r in self.core.storage.query("SELECT id FROM live_modules WHERE hidden=1 ORDER BY id")]}

    # ------------------------------------------------------------------
    # Cameras
    # ------------------------------------------------------------------
    def cameras(self) -> list[dict]:
        now = time.time()
        return [{**r, "ok": now - self.cam_seen.get(r["id"], 0) < 120, "problem": self.cam_bad.get(r["id"], "")}
                for r in self.core.storage.query("SELECT * FROM live_cameras ORDER BY name")]

    def _camera(self, cid: int) -> dict:
        row = self.core.storage.one("SELECT * FROM live_cameras WHERE id=?", (cid,))
        if not row:
            raise LiveError("No such camera", 404)
        return row

    def save_camera(self, cid: int | None, name: str | None = None, url: str | None = None, detector: str | None = None,
                    place: dict | None = None) -> dict:
        if url is not None:
            url = camera_url(url)
        if place:
            self._floor_id(place["floor"])
        if cid is None:
            if not name or not url:
                raise LiveError("A camera needs a name and its picture address")
            cid = self.core.storage.execute("INSERT INTO live_cameras (name) VALUES (?)", (name.strip(),))
        row = self._camera(cid)
        row.update({k: v.strip() for k, v in (("name", name), ("detector", detector)) if v is not None}, **(place or {}))
        self.core.storage.execute("UPDATE live_cameras SET name=?, detector=?, floor=?, x=?, y=?, h=?, turn=?, fov=? WHERE id=?",
                                  (*(row[k] for k in ("name", "detector", "floor", "x", "y", "h", "turn", "fov")), cid))
        if url is not None:                                 # it can hold a password, so it is kept encrypted and never sent back
            self.core.vault.put(f"live.camera.{cid}", url)
            self.cam_bad.pop(cid, None)
        self.wake.set()
        self.core.bus.publish("live.cameras", {})
        return next(c for c in self.cameras() if c["id"] == cid)

    def remove_camera(self, cid: int) -> None:
        self._camera(cid)
        self.core.storage.execute("DELETE FROM live_cameras WHERE id=?", (cid,))
        self.core.vault.delete(f"live.camera.{cid}")
        self.core.bus.publish("live.cameras", {})

    async def frame(self, cid: int) -> tuple[bytes, str]:
        """The camera's picture right now. Only ever kept long enough to show it."""
        self._camera(cid)
        url = self.core.vault.get(f"live.camera.{cid}") or ""
        try:
            async with self.core.http.stream("GET", camera_url(url), timeout=5, follow_redirects=False) as r:
                kind = r.headers.get("content-type", "").split(";")[0].strip().lower()
                if r.status_code != 200:
                    raise LiveError(f"The camera answered with an error ({r.status_code})", 502)
                if kind == "multipart/x-mixed-replace":     # a video stream: take its first whole picture
                    buf = b""
                    async for part in r.aiter_bytes():
                        buf += part
                        a = buf.find(b"\xff\xd8")
                        b = buf.find(b"\xff\xd9", a + 2) if a >= 0 else -1
                        if b > 0:
                            data, kind = buf[a:b + 2], "image/jpeg"
                            break
                        if len(buf) > MAX_FRAME:
                            raise LiveError("The camera sent something that isn't a picture", 502)
                    else:
                        raise LiveError("The camera's video stopped", 502)
                elif kind in ("image/jpeg", "image/png", "image/webp"):
                    data = b""
                    async for part in r.aiter_bytes():
                        data += part
                        if len(data) > MAX_FRAME:
                            raise LiveError("The camera's picture is too big", 502)
                else:
                    raise LiveError("That address doesn't give a picture", 502)
        except httpx.HTTPError as e:
            self.cam_bad[cid] = "It didn't answer"
            raise LiveError("The camera didn't answer. Is it on and connected to Wi-Fi?", 502) from e
        except LiveError as e:
            self.cam_bad[cid] = str(e)
            raise
        self.cam_seen[cid] = time.time()
        self.cam_bad.pop(cid, None)
        return data, kind

    def detection(self, topic: str, payload: bytes) -> None:
        """Something a camera's recogniser saw (Frigate's own messages)."""
        try:
            d = json.loads(payload)
            a = d["after"]
            if d.get("type") != "new" and not (a.get("sub_label") and not (d.get("before") or {}).get("sub_label")):
                return
            cam = self.core.storage.one("SELECT * FROM live_cameras WHERE detector=? COLLATE NOCASE", (str(a["camera"]),))
            label = re.sub(r"[^\w -]", "", str(a["label"]))[:30]
            sub = a.get("sub_label")
            name = re.sub(r"[^\w .'-]", "", str(sub[0] if isinstance(sub, list) else sub))[:40] if sub else None
        except (ValueError, KeyError, TypeError, IndexError):
            return
        if not cam or not label:
            return
        from ..home.house import room_at
        now, room, f = time.time(), None, self.presence.floor(cam["floor"] or "")
        if f:
            room = room_at(f, cam["x"], cam["y"], 2.0)
        what = name or {"person": "Someone", "dog": "A dog", "cat": "A cat", "car": "A car", "package": "A package"}.get(label, f"A {label}")
        self.note("camera", f"{what} seen by {cam['name']}", room, {"camera": cam["id"], "label": label, "name": name})
        if label == "person":
            if name and f:
                self.presence.recognise(name, f["id"], room, now)
            self.alarm("person", f"{what} is at {cam['name']}", "Seen while the house is set to Away.", ("away",))

    async def run_detections(self) -> None:
        """Listens to Frigate through this device's own message broker, once a camera names its Frigate camera."""
        from ..home.mqtt import MqttLink
        while True:
            self.wake.clear()
            if self.core.storage.one("SELECT 1 AS x FROM live_cameras WHERE detector<>''"):
                link = MqttLink(client_id="cloakd-live")
                try:
                    await link.connect(self.detection, ["frigate/events"])
                    await link.wait_closed()
                except (OSError, ConnectionError, asyncio.TimeoutError, ImportError) as e:
                    log.info("camera recognition isn't available: %s", e)
                finally:
                    await link.close()
                await asyncio.sleep(20)
            else:
                await self.wake.wait()

    # ------------------------------------------------------------------
    # The report: what the 3D view's headline says, and what the assistant reads out
    # ------------------------------------------------------------------
    def attention(self) -> list[dict]:
        out = []
        for d in self.core.modules["home"].devices():
            s, at = d["state"], {"id": d["id"], "room": d["room"]}
            if s.get("leak") is True:
                out.append({**at, "level": "danger", "text": f"{d['name']} found water"})
            if s.get("smoke") is True:
                out.append({**at, "level": "danger", "text": f"{d['name']} found smoke"})
            if not d["available"]:
                out.append({**at, "level": "info", "text": f"{d['name']} is offline"})
                continue
            if s.get("lock") == "unlocked":
                out.append({**at, "level": "warn", "text": f"{d['name']} is unlocked"})
            if s.get("contact") is True or (s.get("position") and re.search(r"garage|gate", d["name"], re.I)):
                out.append({**at, "level": "warn", "text": f"{d['name']} is open"})
            if isinstance(s.get("battery"), (int, float)) and s["battery"] <= 15:
                out.append({**at, "level": "info", "text": f"{d['name']} needs a new battery soon ({s['battery']:g}%)"})
        for m in self.modules:
            if not module_ok(m):
                out.append({"module": m["id"], "level": "info", "text": f"Radar {m['id']} isn't answering"})
        for c in self.cameras():
            if c["problem"]:
                out.append({"camera": c["id"], "level": "info", "text": f"{c['name']}: {c['problem'].lower()}"})
        return sorted(out, key=lambda a: ("danger", "warn", "info").index(a["level"]))

    def report(self, private: bool = True) -> dict:
        devs = [d for d in self.core.modules["home"].devices() if d["available"]]
        lights = [d for d in devs if d["kind"] == "light" and d["state"].get("power")]
        locks = [d for d in devs if d["state"].get("lock")]
        temps = [(d["room"] or d["name"], d["state"]["temperature"]) for d in devs if isinstance(d["state"].get("temperature"), (int, float))]
        watts = sum(d["state"]["power_w"] for d in devs if isinstance(d["state"].get("power_w"), (int, float)))
        need = [a for a in self.attention() if a["level"] != "info"]
        imperial = self.core.modules["settings"].get("locale.units") == "imperial"
        say = [f"The house is set to {MODES[self.mode]}."]
        if private and self.modules:
            moving = [p for p in self.presence.known() if not p.quiet]
            still = [p for p in self.presence.known() if p.quiet]
            say.append(f"{_n(len(moving), 'person') if len(moving) == 1 else f'{len(moving)} people'} moving: "
                       + _join([f"{p.name or 'someone'} in the {p.room}" for p in moving]) + "." if moving else "Nobody is moving about.")
            if still:
                say.append("Last seen: " + _join([f"{p.name or 'someone'} in the {p.room}" for p in still]) + ".")
        if not devs:
            say.append("No devices are connected yet.")
        else:
            where = sorted({d["room"] or d["name"] for d in lights})
            say.append(f"{_n(len(lights), 'light')} on" + (f": {_join(where[:4])}." if len(where) <= 4 else ".") if lights else "All the lights are off.")
        if locks and all(d["state"]["lock"] == "locked" for d in locks):
            say.append(f"{'The ' + locks[0]['name'].lower() + ' is' if len(locks) == 1 else 'Every door with a lock is'} locked.")
        if temps:
            t = sum(v for _, v in temps) / len(temps)
            say.append(f"It's about {round(t * 9 / 5 + 32) if imperial else round(t)}° inside.")
        if watts >= 1:
            say.append(f"Measured plugs are using {round(watts)} watts.")
        say.append("Please check: " + "; ".join(a["text"] for a in need) + "." if need else "Nothing needs your attention.")
        return {"mode": self.mode, "say": " ".join(say), "lights_on": len(lights), "watts": round(watts),
                "people": len(self.presence.known()) if private else None, "radar": bool(self.modules) if private else None,
                "attention": len(need), "first": need[0]["text"] if need else ""}

    # ------------------------------------------------------------------
    # Opening the window and signing it in
    # ------------------------------------------------------------------
    def ticket(self, p: Principal, label: str = "live", scopes: set[str] | None = None) -> str:
        """A one-time code in the window's address, so the page signs in as whoever opened it."""
        t = secrets.token_urlsafe(24)
        self.tickets[hashlib.sha256(t.encode()).hexdigest()] = (p.user_id, set(p.scopes) & (scopes or SESSION_SCOPES), time.time() + TICKET_TTL, label)
        return t

    def redeem(self, t: str) -> str:
        user, scopes, until, label = self.tickets.pop(hashlib.sha256(t.encode()).hexdigest(), (0, set(), 0, ""))
        if until < time.time():
            raise LiveError("Open Live Home again from CLOAK", 401)
        return self.core.identity.issue_token(user, label=label, scopes=scopes, ttl=12 * 3600 if label == "live" else PATIENCE)

    def ask_session(self, req: dict) -> None:
        q = Path(os.environ.get("CLOAK_SESSION_DIR", "/run/cloak/session")) / "launch"
        try:
            q.mkdir(parents=True, exist_ok=True)
            tmp = q / f"{time.time_ns()}.tmp"
            with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
                f.write(json.dumps(req))
            tmp.rename(tmp.with_suffix(".json"))
        except OSError as e:
            raise LiveError(f"The display isn't running ({e.strerror})", 503) from e

    def snapshot(self, p: Principal) -> dict:
        """What the home screen's 3D widget shows, and have new stills taken when the house or its lamps changed."""
        if not self.rev:
            return {"ready": False}
        lights = [d for d in self.core.modules["home"].devices() if d["kind"] == "light"]
        key, pic = Picture.key(self.rev, lights, self.places()), self.picture
        browsers = self.core.modules["media"].browsers()
        if pic.due(key) and (browsers["chrome"] or browsers["chromium"]):
            url = (f"http://127.0.0.1:{self.core.config.port}/live/?picture={pic.begin(key)}"
                   f"#t={self.ticket(p, 'picture', {'home:read', 'system:read', 'weather:read'})}")
            try:
                self.ask_session({"app": "live-picture", "url": url})
            except LiveError as e:
                log.info("no picture of the house: %s", e)
        m = pic.meta
        return {"ready": bool(m), "current": m.get("key") == key, **m} if m else {"ready": False}

    def take_picture(self, code: str, body: dict) -> None:
        self.picture.save(code, body)
        try:                                              # the session agent closes that browser
            (Path(os.environ.get("CLOAK_SESSION_DIR", "/run/cloak/session")) / "picture.done").write_text(str(time.time()))
        except OSError:
            pass
        self.core.storage.execute("DELETE FROM tokens WHERE label='picture'")
        self.core.bus.publish("live.picture", {"key": self.picture.meta["key"]})

    def open(self, p: Principal) -> dict:
        if not (self.core.modules["media"].browsers()["chrome"] or self.core.modules["media"].browsers()["chromium"]):
            raise LiveError("Live Home needs a web browser on this device. Add Google Chrome in Apps › Get more apps.", 503)
        # A window that is already open comes forward, but only for the person it belongs to
        db, now = self.core.storage, time.time()
        theirs = db.one("SELECT 1 AS x FROM tokens WHERE label='live' AND user_id=? AND expires_at>?", (p.user_id, now + 600))
        others = db.one("SELECT 1 AS x FROM tokens WHERE label='live' AND user_id<>?", (p.user_id,))
        fresh = not theirs or bool(others)
        if fresh:
            self.sign_out()
        self.ask_session({"app": "live-home", "fresh": fresh,
                          "url": f"http://127.0.0.1:{self.core.config.port}/live/#t={self.ticket(p)}"})
        return {"queued": True}

    def sign_out(self) -> None:
        """An open Live Home window stops working as soon as someone signs out of CLOAK."""
        self.core.storage.execute("DELETE FROM tokens WHERE label='live'")
        self.core.bus.publish("live.signedout", {})

    # ------------------------------------------------------------------
    # Watching the house
    # ------------------------------------------------------------------
    def tell(self, topic: str, data: dict) -> None:
        msg = json.dumps({"topic": topic, "data": data})
        for q in self.watchers:
            while q.qsize() > 30:                           # a slow screen skips ahead rather than falling behind
                q.get_nowait()
            q.put_nowait(msg)

    async def run_events(self) -> None:
        q = self.core.bus.subscribe("home.*")
        known: dict[str, dict] = {k: dict(v) for k, v in self.core.modules["home"].state.items()}
        recent: deque = deque(maxlen=40)
        try:
            while True:
                ev = await q.get()
                d = ev.data
                try:
                    if ev.topic == "home.command":
                        self.commands[d["id"]] = (d.get("by", ""), ev.ts)
                    elif ev.topic == "home.device.state":
                        had = known.setdefault(d["id"], {})
                        fresh = {c: v for c, v in d["changed"].items() if had.get(c) != v}
                        was = {c: had.get(c) for c in fresh}
                        had.update(d["changed"])
                        # the first word from a device after a start isn't news, except danger
                        fresh = {c: v for c, v in fresh.items() if was[c] is not None or (c in ("leak", "smoke") and v)}
                        if fresh:
                            self.device_changed({"id": d["id"], "fresh": fresh, "was": was})
                    elif ev.topic == "home.scene.activated":
                        self.note("scene", f"{d['name']} scene started by {d['by']}")
                    elif ev.topic == "home.automation.ran" and (d["id"], int(ev.ts / 60)) not in recent:
                        recent.append((d["id"], int(ev.ts / 60)))
                        self.note("scene", f"Automation ran: {d['name']}")
                except Exception:  # noqa: BLE001 - one odd message must not stop the timeline
                    log.exception("couldn't note %s", ev.topic)
        finally:
            self.core.bus.unsubscribe(q)

    async def run_clock(self) -> None:
        while True:
            self.take_dropped()
            self.tidy(time.time())
            await asyncio.sleep(600)

    async def run(self) -> None:
        try:
            await asyncio.gather(self.run_events(), self.run_radar(), self.run_detections(), self.run_clock())
        finally:
            self.flush()

    def overview(self, p: Principal) -> dict:
        s, private = self.core.modules["settings"], p.can("home:locks")
        return {"rev": self.rev, "places": self.places(), "mode": self.mode, "since": self.mode_since, "light": s.get("live.light"),
                "cameras": self.cameras() if private else [], "history": s.get("live.history"),
                "radar_address": s.get("live.radar_address"), "attention": self.attention(),
                **(self.people_out() if private else {"people": [], "modules": [], "removed": [], "connected": False}), "spots": s.get("live.spots"),
                "units": s.get("locale.units"), "clock24": s.get("locale.clock_24h"), "still": s.get("appearance.reduce_motion"),
                "me": {"name": p.name, "role": p.role, "scopes": sorted(p.scopes)}}


def _v4():
    from zeroconf import IPVersion
    return IPVersion.V4Only


# ---------------------------------------------------------------------------
# HTTP API
# ---------------------------------------------------------------------------
router = APIRouter(prefix="/live", tags=["live home"])


def live(core: Core = Depends(get_core)) -> Live:
    return core.modules["live"]


def _err(e: Exception) -> HTTPException:
    return HTTPException(getattr(e, "status", 400), str(e))


class TicketIn(BaseModel):
    ticket: str = Field(min_length=20, max_length=80)


class PlaceIn(BaseModel):
    floor: str = Field(max_length=21)
    x: float = Field(ge=-500, le=500)
    y: float = Field(ge=-500, le=500)
    h: float = Field(1.2, ge=0, le=10)


class CameraPlace(PlaceIn):
    turn: float = Field(0, ge=-360, le=360)
    fov: float = Field(80, ge=10, le=180)


class CameraIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=40)
    url: str | None = Field(None, max_length=500)
    detector: str | None = Field(None, max_length=40, pattern=r"^[\w-]*$")
    place: CameraPlace | None = None


class ModeIn(BaseModel):
    mode: str = Field(max_length=10)


class LightIn(BaseModel):
    light: Literal["sun", "day", "lights"]


class PoseIn(BaseModel):
    x: float = Field(ge=-49, le=49)
    y: float = Field(ge=-49, le=49)
    turn: float = Field(ge=-360, le=720)
    flip: bool = False
    floor: str | None = Field(None, max_length=21)
    fixed: bool = False                 # somebody said so, rather than CLOAK working it out
    auto: bool | None = None            # may CLOAK work out which way it points?


class FloorIn(BaseModel):
    floor: str = Field(max_length=21)


class HistoryIn(BaseModel):
    keep: bool


class SpotsIn(BaseModel):
    show: bool


class AutoIn(BaseModel):
    auto: bool


class RadarIn(BaseModel):
    address: str = Field("", max_length=40)


@router.post("/session")
def session(body: TicketIn, request: Request, lv: Live = Depends(live)):
    if not is_local_request(request):
        raise HTTPException(403, "Live Home opens on the CLOAK screen")
    try:
        return {"token": lv.redeem(body.ticket)}
    except LiveError as e:
        raise _err(e) from None


@router.get("")
def overview(p: Principal = Depends(require("home:read")), lv: Live = Depends(live)):
    return lv.overview(p)


@router.get("/report")
def report(p: Principal = Depends(require("home:read")), lv: Live = Depends(live)):
    return lv.report(p.can("home:locks"))


@router.post("/open")
def open_window(p: Principal = Depends(require("home:read")), lv: Live = Depends(live)):
    try:
        return lv.open(p)
    except LiveError as e:
        raise _err(e) from None


@router.post("/away")
def put_away(_: Principal = Depends(require("home:read")), lv: Live = Depends(live)):
    """Back to the CLOAK screen; the window stays ready behind it."""
    try:
        lv.ask_session({"app": "live-home", "hide": True})
    except LiveError as e:
        raise _err(e) from None
    return {"ok": True}


@router.get("/house")
def get_house(request: Request, _: Principal = Depends(require("home:read")), lv: Live = Depends(live)):
    if not lv.rev:
        raise HTTPException(404, "No house file yet")
    tag = f'"{lv.rev}"'
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304)
    return Response(lv.file.read_bytes(), media_type="application/json",
                    headers={"Content-Encoding": "gzip", "ETag": tag, "Cache-Control": "private, no-cache"})


@router.get("/plan")
def get_plan(_: Principal = Depends(require("home:read")), lv: Live = Depends(live)):
    """Walls and rooms only, small enough for the home screen's little live map."""
    if not lv.house:
        raise HTTPException(404, "No house file yet")
    return {"rev": lv.rev, "floors": [{"id": f["id"], "name": f["name"], "outline": f["outline"],
                                       "walls": [[w["x0"], w["y0"], w["x1"], w["y1"]] for w in f["walls"]],
                                       "rooms": [{"name": r["name"], "label": r["label"], "parts": r["parts"]} for r in f["rooms"]]}
                                      for f in lv.house["floors"]]}


@router.get("/picture")
def get_picture(p: Principal = Depends(require("home:read")), lv: Live = Depends(live)):
    return lv.snapshot(p)


@router.put("/picture", status_code=204)
async def put_picture(request: Request, code: str = "", _: Principal = Depends(require("home:read")), lv: Live = Depends(live)):
    data = b""
    async for part in request.stream():
        data += part
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Too big")
    try:
        body = json.loads(data)
        if not isinstance(body, dict):
            raise ValueError("not an object")
        await asyncio.to_thread(lv.take_picture, code, body)
    except (PictureError, ValueError, TypeError) as e:
        raise HTTPException(400, str(e)) from None


@router.get("/picture/{name}")
def picture_part(name: str, request: Request, token: str = "", c: str = "", lv: Live = Depends(live)):
    """One of the stills. The home screen's Image element can't send headers, so the token may come in the query."""
    from ..common.auth import AuthError
    try:
        p = lv.core.identity.resolve(token or request.headers.get("authorization", "").removeprefix("Bearer ").strip())
    except AuthError as e:
        raise HTTPException(401, "Not signed in") from e
    if not p.can("home:read"):
        raise HTTPException(403, "Not allowed")
    if not re.fullmatch(r"day|night|lamp\d{1,2}", name) or not re.fullmatch(r"([0-9a-fA-F]{6})?", c):
        raise HTTPException(404, "No such picture")
    try:
        data = lv.picture.read(name, c.lower())
    except LookupError as e:
        raise HTTPException(404, str(e)) from None
    return Response(data, media_type="image/png", headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


@router.put("/house")
async def put_house(request: Request, _: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    from ..home.house import MAX_FILE
    data = b""
    async for part in request.stream():
        data += part
        if len(data) > MAX_FILE:
            raise HTTPException(413, "That file is too big to be a house file.")
    try:
        return await asyncio.to_thread(lv.save_house, data)
    except HouseError as e:
        raise HTTPException(400, str(e)) from None


@router.delete("/house", status_code=204)
def delete_house(_: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    lv.remove_house()


@router.post("/rooms")
def add_rooms(_: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    return {"added": lv.add_rooms()}


@router.put("/places/{did}")
def put_place(did: str, body: PlaceIn, _: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    try:
        return lv.place(did, body.floor, body.x, body.y, body.h)
    except LiveError as e:
        raise _err(e) from None


@router.delete("/places/{did}", status_code=204)
def delete_place(did: str, _: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    lv.unplace(did)


@router.post("/light")
def set_light(body: LightIn, p: Principal = Depends(require("home:control")), lv: Live = Depends(live)):
    """How the 3D house is lit, here and on the home screen's widget."""
    lv.core.modules["settings"].set("live.light", body.light, p)
    lv.core.bus.publish("live.light", {"light": body.light})
    return {"light": body.light}


@router.post("/mode")
def set_mode(body: ModeIn, p: Principal = Depends(require("home:locks")), lv: Live = Depends(live)):
    try:
        return lv.set_mode(body.mode, p)
    except LiveError as e:
        raise _err(e) from None


@router.get("/history")
def history(hours: float = 24, p: Principal = Depends(require("home:read")), lv: Live = Depends(live)):
    hours = max(0.1, min(hours, 168))
    private = p.can("home:locks")
    now = time.time()
    return {"now": now, "events": lv.events(now - hours * 3600, private),
            "tracks": lv.tracks(now - min(hours, 24) * 3600) if private else [],
            "floors": [f["id"] for f in (lv.house or {}).get("floors", [])]}


@router.put("/history")
def keep_history(body: HistoryIn, p: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    lv.core.modules["settings"].set("live.history", body.keep, p)
    if not body.keep:
        lv.buffer = []
        lv.core.storage.execute("DELETE FROM live_tracks")
    return {"history": body.keep}


@router.delete("/history", status_code=204)
def clear_history(_: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    lv.forget()


@router.get("/cameras")
def cameras(_: Principal = Depends(require("home:locks")), lv: Live = Depends(live)):
    return lv.cameras()


@router.post("/cameras", status_code=201)
def add_camera(body: CameraIn, _: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    try:
        return lv.save_camera(None, body.name, body.url, body.detector, body.place.model_dump() if body.place else None)
    except LiveError as e:
        raise _err(e) from None


@router.patch("/cameras/{cid}")
def edit_camera(cid: int, body: CameraIn, _: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    try:
        return lv.save_camera(cid, body.name, body.url, body.detector, body.place.model_dump() if body.place else None)
    except LiveError as e:
        raise _err(e) from None


@router.delete("/cameras/{cid}", status_code=204)
def delete_camera(cid: int, _: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    try:
        lv.remove_camera(cid)
    except LiveError as e:
        raise _err(e) from None


@router.get("/cameras/{cid}/frame")
async def camera_frame(cid: int, request: Request, token: str = "", lv: Live = Depends(live)):
    """The home screen's Image element can't send headers, so the token may come in the query."""
    from ..common.auth import AuthError
    try:
        p = lv.core.identity.resolve(token or request.headers.get("authorization", "").removeprefix("Bearer ").strip())
    except AuthError as e:
        raise HTTPException(401, "Not signed in") from e
    if not p.can("home:locks"):
        raise HTTPException(403, "Cameras are for the adults in the house")
    try:
        data, kind = await lv.frame(cid)
    except LiveError as e:
        raise _err(e) from None
    return Response(data, media_type=kind, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.put("/radar")
async def radar_address(body: RadarIn, p: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    """Where to find the radar modules, if CLOAK can't find them by itself. Empty: look for them."""
    try:
        if body.address:
            home_address(body.address.split(":")[0] if _own_test_house() else body.address)
        lv.core.modules["settings"].set("live.radar_address", body.address, p)
    except LiveError as e:
        raise _err(e) from None
    lv.radar_ip = None
    return {"address": body.address}


def module_id(mid: str) -> str:
    if not MODULE_ID.fullmatch(mid):
        raise HTTPException(404, "No such module")
    return mid


@router.put("/spots")
def show_spots(body: SpotsIn, p: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    """Show good places for radar modules in the house, or don't."""
    lv.core.modules["settings"].set("live.spots", body.show, p)
    return {"show": body.show}


@router.post("/radar/search")
async def radar_search(_: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    """Look for the modules on the home network now."""
    lv.radar_ip = await lv.find_radar()
    if not lv.radar_ip:
        raise HTTPException(404, "No radar module answers on your home network. Check that it has power and is on the same Wi-Fi.")
    return {"found": True}


@router.get("/radar/{mid}/trail")
async def radar_trail(mid: str = Depends(module_id), _: Principal = Depends(require("home:locks")), lv: Live = Depends(live)):
    try:
        r = await lv.ask_radar("GET", "/trail", params={"id": mid})
    except LiveError as e:
        raise _err(e) from None
    return Response(lv.trail_since(mid, r.content), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


@router.put("/radar/{mid}/pose")
async def radar_pose(body: PoseIn, mid: str = Depends(module_id), _: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    """Where a module is. When somebody said so CLOAK keeps it too, so it also works for a module that is unplugged."""
    try:
        if body.floor:
            lv._floor_id(body.floor)
        try:
            await lv.ask_radar("POST", "/pose", headers={"X-Cloak": "1"},
                               content=f"{mid} {round(body.x * 100)} {round(body.y * 100)} {round(body.turn * 10)} {int(body.flip)}")
        except LiveError:
            if not body.fixed:
                raise
    except LiveError as e:
        raise _err(e) from None
    pose = json.dumps({"x": round(body.x, 2), "y": round(body.y, 2), "turn": round(body.turn % 360, 1), "flip": body.flip}) if body.fixed else None
    for m in lv.heard:                                      # until the module itself says so, in a moment
        if isinstance(m, dict) and m.get("id") == mid:
            m.update(pose=[round(body.x * 100), round(body.y * 100), round(body.turn * 10), int(body.flip)], checked=True)
    lv.say_module(mid, pose=pose, fresh=0, **({"floor": body.floor} if body.floor else {}), **({"auto": int(body.auto)} if body.auto is not None else {}))
    return {"ok": True}


@router.put("/radar/{mid}/auto")
async def radar_auto(body: AutoIn, mid: str = Depends(module_id), _: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    """May CLOAK work out by itself which way this module points?"""
    lv.say_module(mid, auto=int(body.auto))
    return {"auto": body.auto}


@router.put("/radar/{mid}/floor")
async def radar_floor(body: FloorIn, mid: str = Depends(module_id), _: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    try:
        lv._floor_id(body.floor)
    except LiveError as e:
        raise _err(e) from None
    lv.say_module(mid, floor=body.floor)
    return {"id": mid, "floor": body.floor}


@router.post("/radar/{mid}/reset")
async def radar_reset(mid: str = Depends(module_id), _: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    """Forget where a module is and what it saw so far. This also brings back one that was removed."""
    lv.say_module(mid, pose=None, fresh=1, auto=1, hidden=0, reset_at=time.time())
    return {"ok": True}


@router.delete("/radar/{mid}")
async def radar_remove(mid: str = Depends(module_id), _: Principal = Depends(require("home:admin")), lv: Live = Depends(live)):
    """Stop using a module, until somebody adds it back."""
    lv.say_module(mid, hidden=1)
    lv.note("module", f"Radar {mid} was removed", meta={"module": mid})
    return {"ok": True}


@router.websocket("/stream")
async def stream(ws: WebSocket, token: str = ""):
    """Everything the 3D view needs to stay current. People and modules only for owners and adults."""
    core: Core = ws.app.state.core
    try:
        p = core.identity.resolve(token)
    except AuthError:
        p = None
    if p is None or not p.can("home:read"):
        await ws.close(code=4401)
        return
    await ws.accept()
    lv: Live = core.modules["live"]
    out: asyncio.Queue = asyncio.Queue()
    private = p.can("home:locks")
    bus = core.bus.subscribe("*")

    async def relay() -> None:
        while True:
            ev = await bus.get()
            if ev.topic == "live.signedout":
                return
            if not ev.topic.startswith(("home.", "live.")) and ev.topic not in ("notify.created", "system.setting.changed"):
                continue
            if not private and (ev.topic == "live.cameras" or (ev.topic == "live.event" and ev.data.get("kind") in PRIVATE)
                                or (ev.topic == "notify.created" and ev.data.get("source") == "live")):
                continue
            out.put_nowait(ev.to_json())

    async def send() -> None:
        while True:
            await ws.send_text(await out.get())

    async def listen() -> None:                             # ends when the window closes
        while True:
            await ws.receive_text()

    if private:
        lv.watchers.add(out)
    tasks = [asyncio.create_task(f()) for f in (relay, send, listen)]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            e = t.exception()
            if e and not isinstance(e, (WebSocketDisconnect, RuntimeError)):
                log.warning("live view connection: %s", e)
    finally:
        lv.watchers.discard(out)
        core.bus.unsubscribe(bus)
        for t in tasks:
            t.cancel()
        await asyncio.wait(tasks)


# ---------------------------------------------------------------------------
# The page itself (cloak/liveview), served at /live/ on this device only
# ---------------------------------------------------------------------------
PAGE_DIR = Path(__file__).resolve().parents[1] / "liveview"
CSP = ("default-src 'none'; script-src 'self'; worker-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "font-src 'self'; connect-src 'self' blob: {ws}; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def attach(app, core: Core) -> None:
    from fastapi.staticfiles import StaticFiles
    app.mount("/live", StaticFiles(directory=PAGE_DIR, html=True), name="live")
    csp = CSP.format(ws=f"ws://127.0.0.1:{core.config.port}")

    @app.middleware("http")
    async def page_headers(request: Request, call_next):
        resp = await call_next(request)
        if request.url.path.startswith("/live"):
            resp.headers.update({"Content-Security-Policy": csp, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                                 "Cache-Control": "no-cache", "Cross-Origin-Opener-Policy": "same-origin"})
        return resp
