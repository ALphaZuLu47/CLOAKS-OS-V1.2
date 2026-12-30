"""Who is where: turns what every radar module sees into people on the floor plan.

A module reports up to three moving targets in its own terms (millimetres to its right and
straight out). Knowing where the module hangs, each target becomes a spot in the house.
Two modules that see the same person give one person, not two. Radar can't tell who someone
is, and it loses people who sit still, so someone who fades away in the middle of a room is
kept as "last seen here" for a while rather than claimed to be gone or still there.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .house import room_at

MM = 1 / 304.8                       # millimetres to feet
SAME, FOLLOW, AGAIN = 3.0, 4.5, 10.0     # feet
GONE, QUIET_FOR = 1.5, 600.0             # seconds
SETTLED = 4                              # sightings in a row before it counts as a person


def to_house(pose: dict, right: float, out: float) -> tuple[float, float]:
    a, r, f = math.radians(pose["turn"]), right * MM * (-1 if pose.get("flip") else 1), out * MM
    c, s = math.cos(a), math.sin(a)
    return pose["x"] + f * c + r * s, pose["y"] + f * s - r * c


@dataclass
class Person:
    id: int
    floor: str
    x: float
    y: float
    room: str
    since: float                     # in this room since
    seen: float                      # last actually seen moving
    hits: int = 1
    quiet: bool = False
    name: str | None = None          # only ever from a camera that recognised someone
    named_at: float = 0.0

    def out(self) -> dict:
        return {"id": self.id, "floor": self.floor, "x": round(self.x, 2), "y": round(self.y, 2), "room": self.room,
                "since": self.since, "seen": self.seen, "quiet": self.quiet, "name": self.name}


@dataclass
class Presence:
    house: dict | None = None
    people: list[Person] = field(default_factory=list)
    _next: int = 1

    def floor(self, fid: str) -> dict | None:
        return next((f for f in (self.house or {}).get("floors", []) if f["id"] == fid), None)

    def spots(self, modules: list[dict]) -> list[dict]:
        """Every target of every working module, on the plan, with double sightings joined."""
        out: list[dict] = []
        for m in modules:
            f = self.floor(m.get("floor", ""))
            if not f or not m.get("pose") or not m.get("checked") or m.get("age", 0) > 2500 or m.get("seen", 0) > 1500:
                continue
            for t in m.get("t", []):
                if not t[0] and not t[1]:
                    continue
                x, y = to_house(m["pose"], t[0], t[1])
                room = room_at(f, x, y, 1.0)
                if room is None:                 # behind an outside wall: a reflection, not a person
                    continue
                w = 1 / (1 + math.hypot(t[0], t[1]) / 1500)      # nearer the module, better the reading
                d = next((d for d in out if d["floor"] == f["id"] and m["id"] not in d["by"]
                          and math.hypot(d["x"] - x, d["y"] - y) < SAME), None)
                if d:
                    s = d["w"] + w
                    d["x"], d["y"], d["w"] = (d["x"] * d["w"] + x * w) / s, (d["y"] * d["w"] + y * w) / s, s
                    d["by"].add(m["id"])
                else:
                    out.append({"floor": f["id"], "x": x, "y": y, "w": w, "by": {m["id"]}})
        return out

    def update(self, modules: list[dict], now: float) -> list[tuple[str, Person, str]]:
        """Take in one round of readings. Returns what changed: ("arrived" | "moved" | "left", person, previous room)."""
        events, free = [], [p for p in self.people]
        for d in self.spots(modules):
            f = self.floor(d["floor"])
            near = sorted(((math.hypot(p.x - d["x"], p.y - d["y"]), p) for p in free if p.floor == d["floor"]
                           and math.hypot(p.x - d["x"], p.y - d["y"]) < (AGAIN if p.quiet else FOLLOW)),
                          key=lambda e: (e[1].quiet, e[0]))
            if near:
                p = near[0][1]
                free.remove(p)
                k = 1.0 if p.quiet else 0.55
                p.x, p.y = p.x + (d["x"] - p.x) * k, p.y + (d["y"] - p.y) * k
                p.quiet, p.seen, p.hits = False, now, p.hits + 1
                room = room_at(f, p.x, p.y, 1.0) or p.room
                if p.hits == SETTLED:
                    p.room, p.since = room, now
                    events.append(("arrived", p, ""))
                elif p.hits > SETTLED and room != p.room and room_at(f, p.x, p.y) == room:
                    was, p.room, p.since = p.room, room, now
                    events.append(("moved", p, was))
            else:
                self.people.append(Person(self._next, d["floor"], d["x"], d["y"], room_at(f, d["x"], d["y"], 1.0) or "", now, now))
                self._next += 1
        keep = []
        for p in self.people:
            gone = now - p.seen
            if gone <= GONE:
                keep.append(p)
            elif p.hits < SETTLED:
                continue                         # a flicker, never a person
            elif not p.quiet and self._at_exit(p):
                events.append(("left", p, p.room))
            elif gone < QUIET_FOR:
                p.quiet = True
                keep.append(p)
            else:
                events.append(("left", p, p.room))
        self.people = keep
        return events

    def _at_exit(self, p: Person) -> bool:
        f = self.floor(p.floor)
        return any(math.hypot(p.x - x, p.y - y) < 4 for x, y in f["doors"]) if f else False

    def known(self) -> list[Person]:
        return [p for p in self.people if p.hits >= SETTLED]

    def recognise(self, name: str, floor: str, room: str | None, now: float) -> Person | None:
        """A camera put a name to someone. It goes to the person there only if there is just one it can be."""
        here = [p for p in self.known() if p.floor == floor and (room is None or p.room == room) and not p.quiet]
        if len(here) != 1:
            return None
        for p in self.people:
            if p.name == name:
                p.name = None
        here[0].name, here[0].named_at = name, now
        return here[0]
