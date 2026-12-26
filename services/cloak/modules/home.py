"""/api/v1/home: CLOAK HOME, smart-device control.

The hub keeps one registry of devices from every protocol adapter, stores the
household's names, rooms, scenes and automations, and is the only place that
commands devices. Safety rules live here, not in the adapters:

* Unlocking a lock needs the home:locks permission and the person's PIN.
* Scenes and automations may lock, but never unlock.
* Devices found nearby that you might not own (Bluetooth sensors, Wi-Fi
  devices) are listed as "found" until someone adds them. Zigbee, Z-Wave and
  Matter devices only exist after pairing, so they're added straight away.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from datetime import datetime
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..common.auth import ROLES, AuthError, Principal
from ..core import Core, get_core, require
from ..home.adapters.base import Adapter, AdapterError
from ..home.model import CAPABILITIES, DeviceInfo, coerce, kind_for

log = logging.getLogger("cloak.home")

MIGRATIONS = [
    """
    CREATE TABLE home_rooms (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE,
        sort INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE home_devices (
        id TEXT PRIMARY KEY,
        protocol TEXT NOT NULL,
        native_id TEXT NOT NULL,
        name TEXT NOT NULL,
        custom_name TEXT,
        room_id INTEGER REFERENCES home_rooms(id) ON DELETE SET NULL,
        kind TEXT NOT NULL,
        manufacturer TEXT NOT NULL DEFAULT '',
        model TEXT NOT NULL DEFAULT '',
        caps TEXT NOT NULL,
        meta TEXT NOT NULL DEFAULT '{}',
        last_state TEXT NOT NULL DEFAULT '{}',
        favorite INTEGER NOT NULL DEFAULT 0,
        added_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE home_scenes (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE,
        icon TEXT NOT NULL DEFAULT 'scene',
        actions TEXT NOT NULL
    );
    CREATE TABLE home_automations (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        enabled INTEGER NOT NULL DEFAULT 1,
        trigger TEXT NOT NULL,
        conditions TEXT NOT NULL DEFAULT '[]',
        actions TEXT NOT NULL,
        last_run TEXT
    );
    INSERT INTO home_rooms (name, sort) VALUES ('Living room', 1), ('Kitchen', 2), ('Bedroom', 3), ('Hallway', 4);
    """
]

AUTOMATION = Principal(user_id=0, name="Automation", role="owner", scopes=set(ROLES["owner"]))
# Covers that are a way into the house: opening them from a phone has the same rules as unlocking
ENTRANCE_RE = re.compile(r"garage|gate|door|entrance|garaje|puerta", re.I)
OPS = ("eq", "above", "below", "changes")


class HomeError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class Home:
    def __init__(self, core: Core, adapters: list[Adapter] | None = None):
        self.core = core
        core.storage.migrate("home", MIGRATIONS)
        self.state: dict[str, dict] = {}            # device id -> current state
        self.available: dict[str, bool] = {}
        self.discovered: dict[str, dict] = {}       # found nearby, not added
        self.pairing: dict[str, dict] = {}          # protocol -> latest pairing message
        self._fired: set[str] = set()
        self._tasks: list[asyncio.Task] = []
        for row in core.storage.query("SELECT id, last_state FROM home_devices"):
            self.state[row["id"]] = json.loads(row["last_state"])
            self.available[row["id"]] = False       # until its adapter reports in
        self.adapters: dict[str, Adapter] = {}
        for a in adapters if adapters is not None else self._default_adapters():
            self.add_adapter(a)

    def _default_adapters(self) -> list[Adapter]:
        from ..home.adapters.bluetooth import BluetoothAdapter
        from ..home.adapters.lan import LanAdapter
        from ..home.adapters.matter import MatterAdapter
        from ..home.adapters.zigbee import ZigbeeAdapter
        from ..home.adapters.zwave import ZWaveAdapter
        out = [MatterAdapter(self), ZigbeeAdapter(self), ZWaveAdapter(self), BluetoothAdapter(self),
               LanAdapter(self, self.core.http)]
        if os.environ.get("CLOAK_HOME_DEMO") == "1":          # simulated devices for development only
            from ..home.adapters.demo import DemoAdapter
            out.append(DemoAdapter(self))
        return out

    def add_adapter(self, a: Adapter) -> None:
        self.adapters[a.protocol] = a
        if hasattr(a, "remember"):
            for row in self.core.storage.query("SELECT native_id, meta FROM home_devices WHERE protocol=?", (a.protocol,)):
                a.remember(row["native_id"], json.loads(row["meta"]))

    async def start(self) -> None:
        for a in self.adapters.values():
            a.start()
        self._tasks.append(asyncio.create_task(self.run_clock(), name="home-clock"))

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        for a in self.adapters.values():
            await a.stop()
        self.save_states()

    # ------------------------------------------------------------------
    # Called by adapters
    # ------------------------------------------------------------------
    def has(self, did: str) -> bool:
        return self.core.storage.one("SELECT 1 AS x FROM home_devices WHERE id=?", (did,)) is not None

    def get(self, did: str, default=None) -> dict | None:
        row = self.core.storage.one("SELECT * FROM home_devices WHERE id=?", (did,))
        return self._out(row) if row else default

    def upsert(self, info: DeviceInfo) -> None:
        did = info.id
        meta = {}
        a = self.adapters.get(info.protocol)
        if a is not None and hasattr(a, "record_meta"):
            meta = a.record_meta(info.native_id)
        existing = self.core.storage.one("SELECT id FROM home_devices WHERE id=?", (did,))
        caps = json.dumps(info.caps)
        if existing:
            self.core.storage.execute(
                "UPDATE home_devices SET name=?, kind=?, manufacturer=?, model=?, caps=?, meta=? WHERE id=?",
                (info.name, info.kind or kind_for(info.caps), info.manufacturer, info.model, caps, json.dumps(meta), did))
        else:
            self.core.storage.execute(
                "INSERT INTO home_devices (id, protocol, native_id, name, kind, manufacturer, model, caps, meta) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (did, info.protocol, info.native_id, info.name, info.kind or kind_for(info.caps),
                 info.manufacturer, info.model, caps, json.dumps(meta)))
            self.discovered.pop(did, None)
            self.pairing_progress(info.protocol, f"Added {info.name}.", done=True)
            if "notify" in self.core.modules:
                self.core.modules["notify"].create("home", f"New device: {info.name}",
                                                   f"{self.adapter_label(info.protocol)} · tap Home to name it and choose a room")
        self.state.setdefault(did, {}).update(info.state)
        self.available[did] = info.available
        self.core.bus.publish("home.device.updated", self.get(did) or {})

    def update_state(self, did: str, changes: dict) -> None:
        if not changes or not self.has(did):
            return
        old = dict(self.state.get(did, {}))
        cur = self.state.setdefault(did, {})
        cur.update(changes)
        self.available[did] = True
        self.core.bus.publish("home.device.state", {"id": did, "state": cur, "changed": changes})
        self.check_device_triggers(did, old, cur, changes)

    def set_available(self, did: str, ok: bool) -> None:
        if self.available.get(did) != ok and self.has(did):
            self.available[did] = ok
            self.core.bus.publish("home.device.available", {"id": did, "available": ok})

    def mark_protocol_unavailable(self, protocol: str) -> None:
        for row in self.core.storage.query("SELECT id FROM home_devices WHERE protocol=?", (protocol,)):
            self.set_available(row["id"], False)

    def sync_protocol(self, protocol: str, present: set[str], keep: Callable[[dict], bool] | None = None) -> None:
        """The radio service listed its devices; forget any it no longer has."""
        for row in self.core.storage.query("SELECT * FROM home_devices WHERE protocol=?", (protocol,)):
            if row["native_id"] not in present and not (keep and keep(row)):
                self._delete(row["id"])

    def forget(self, protocol: str, native_id: str) -> None:
        self._delete(f"{protocol}:{native_id}")

    def discover(self, info: DeviceInfo, note: str = "", addable: bool = True) -> None:
        if self.has(info.id):
            return
        first = info.id not in self.discovered
        self.discovered[info.id] = {"info": info, "note": note, "addable": addable, "seen": time.time()}
        if first:
            self.core.bus.publish("home.discovered", self._disc_out(info.id))

    def pairing_progress(self, protocol: str, message: str, needs: str | None = None,
                         hint: str = "", done: bool = False) -> None:
        self.pairing[protocol] = {"protocol": protocol, "message": message, "needs": needs, "hint": hint,
                                  "done": done, "at": time.time()}
        self.core.bus.publish("home.pairing", self.pairing[protocol])

    # ------------------------------------------------------------------
    # Registry views
    # ------------------------------------------------------------------
    def adapter_label(self, protocol: str) -> str:
        a = self.adapters.get(protocol)
        return a.label if a else protocol

    def _out(self, row: dict) -> dict:
        room = self.core.storage.one("SELECT name FROM home_rooms WHERE id=?", (row["room_id"],)) if row["room_id"] else None
        return {
            "id": row["id"], "protocol": row["protocol"], "protocol_label": self.adapter_label(row["protocol"]),
            "name": row["custom_name"] or row["name"], "default_name": row["name"],
            "room_id": row["room_id"], "room": room["name"] if room else None, "kind": row["kind"],
            "manufacturer": row["manufacturer"], "model": row["model"], "caps": json.loads(row["caps"]),
            "state": self.state.get(row["id"], {}), "available": self.available.get(row["id"], False),
            "favorite": bool(row["favorite"]),
        }

    def devices(self, room_id: int | None = None) -> list[dict]:
        rows = self.core.storage.query(
            "SELECT d.* FROM home_devices d LEFT JOIN home_rooms r ON r.id = d.room_id "
            "ORDER BY r.sort IS NULL, r.sort, COALESCE(d.custom_name, d.name) COLLATE NOCASE")
        out = [self._out(r) for r in rows]
        return [d for d in out if room_id is None or d["room_id"] == room_id]

    def rooms(self) -> list[dict]:
        return self.core.storage.query("SELECT id, name, sort FROM home_rooms ORDER BY sort, name")

    def _disc_out(self, did: str) -> dict:
        d = self.discovered[did]
        i: DeviceInfo = d["info"]
        return {"id": did, "protocol": i.protocol, "protocol_label": self.adapter_label(i.protocol), "name": i.name,
                "manufacturer": i.manufacturer, "model": i.model, "kind": i.kind or kind_for(i.caps),
                "features": [CAPABILITIES[c]["label"] for c in i.caps if c in CAPABILITIES],
                "state": i.state, "note": d["note"], "addable": d["addable"]}

    def discovered_list(self) -> list[dict]:
        return [self._disc_out(k) for k in sorted(self.discovered, key=lambda k: -self.discovered[k]["seen"])]

    def protocols(self) -> list[dict]:
        return [a.status() for a in self.adapters.values()]

    def save_states(self) -> None:
        for did, st in self.state.items():
            self.core.storage.execute("UPDATE home_devices SET last_state=? WHERE id=?",
                                      (json.dumps({k: v for k, v in st.items() if k != "button"}), did))

    # ------------------------------------------------------------------
    # Household actions
    # ------------------------------------------------------------------
    def _device_row(self, did: str) -> dict:
        row = self.core.storage.one("SELECT * FROM home_devices WHERE id=?", (did,))
        if row is None:
            raise HomeError("No such device", 404)
        return row

    async def set(self, p: Principal, did: str, changes: dict, pin: str | None = None,
                  allow_unlock: bool = True) -> dict:
        if not p.can("home:control"):
            raise HomeError(f"{p.name} can't control devices", 403)
        row = self._device_row(did)
        caps = json.loads(row["caps"])
        clean: dict[str, Any] = {}
        for c, v in changes.items():
            if c not in caps:
                raise HomeError(f"{row['custom_name'] or row['name']} doesn't have {CAPABILITIES.get(c, {}).get('label', c).lower()}")
            try:
                clean[c] = coerce(c, caps[c], v)
            except ValueError as e:
                raise HomeError(str(e)) from None
        if not clean:
            raise HomeError("Nothing to change")
        if clean.get("lock") == "unlocked":
            if not allow_unlock:
                raise HomeError("Scenes and automations can lock doors but never unlock them", 403)
            self._check_pin(p, pin, "unlock doors", "unlock")
        entrance = ENTRANCE_RE.search(f"{row['name']} {row['custom_name'] or ''} {row['model']}")
        if (p.label or "").startswith("phone:") and entrance and (clean.get("cover") == "open" or clean.get("position", 0) > 0):
            self._check_pin(p, pin, "open this from a phone", "open this")
        if "brightness" in clean and clean["brightness"] > 0 and "power" in caps and "power" not in clean \
                and not self.state.get(did, {}).get("power"):
            clean["power"] = True
        adapter = self.adapters.get(row["protocol"])
        if adapter is None:
            raise HomeError(f"{row['protocol']} isn't available on this device", 503)
        try:
            await adapter.set(row["native_id"], clean)
        except AdapterError as e:
            raise HomeError(str(e), 502) from None
        self.core.bus.publish("home.command", {"id": did, "changes": clean, "by": p.name})
        return {"id": did, "sent": clean}

    def _check_pin(self, p: Principal, pin: str | None, action: str, short: str) -> None:
        if not p.can("home:locks"):
            raise HomeError(f"{'This phone' if (p.label or '').startswith('phone:') else p.name} isn't allowed to {action}", 403)
        if p.user_id and not pin:
            raise HomeError(f"Enter your PIN to {short}", 428)
        if p.user_id:
            try:
                self.core.identity.verify_pin(p.user_id, str(pin))
            except AuthError as e:
                # 401 would tell a phone that it was signed out; a wrong PIN isn't that
                raise HomeError(str(e), 403 if e.status == 401 and (p.label or "").startswith("phone:") else e.status) from None

    def edit(self, did: str, name: str | None = None, room_id: int | None | str = "keep",
             favorite: bool | None = None) -> dict:
        self._device_row(did)
        if name is not None:
            self.core.storage.execute("UPDATE home_devices SET custom_name=? WHERE id=?", (name.strip() or None, did))
        if room_id != "keep":
            if room_id is not None and not self.core.storage.one("SELECT 1 AS x FROM home_rooms WHERE id=?", (room_id,)):
                raise HomeError("No such room", 404)
            self.core.storage.execute("UPDATE home_devices SET room_id=? WHERE id=?", (room_id, did))
        if favorite is not None:
            self.core.storage.execute("UPDATE home_devices SET favorite=? WHERE id=?", (int(favorite), did))
        out = self.get(did)
        self.core.bus.publish("home.device.updated", out)
        return out

    async def remove(self, did: str) -> None:
        row = self._device_row(did)
        a = self.adapters.get(row["protocol"])
        if a is not None:
            try:
                await a.remove(row["native_id"])
            except AdapterError:
                pass
        self._delete(did)

    def _delete(self, did: str) -> None:
        if self.core.storage.execute("DELETE FROM home_devices WHERE id=?", (did,)):
            self.state.pop(did, None)
            self.available.pop(did, None)
            self.core.bus.publish("home.device.removed", {"id": did})

    def add_discovered(self, did: str) -> dict:
        d = self.discovered.get(did)
        if d is None:
            raise HomeError("That device isn't nearby any more", 404)
        if not d["addable"]:
            raise HomeError(d["note"] or "This device can't be added directly")
        self.upsert(d["info"])
        return self.get(did)

    async def pair(self, protocol: str, params: dict) -> dict:
        a = self.adapters.get(protocol)
        if a is None:
            raise HomeError("Unknown kind of device", 404)
        try:
            out = await a.pair(params)
        except AdapterError as e:
            self.pairing_progress(protocol, str(e), done=True)
            raise HomeError(str(e), 502) from None
        if out.get("instructions"):
            self.pairing_progress(protocol, out["instructions"])
        return out

    # rooms
    def add_room(self, name: str) -> dict:
        try:
            rid = self.core.storage.execute("INSERT INTO home_rooms (name, sort) VALUES (?, (SELECT COALESCE(MAX(sort),0)+1 FROM home_rooms))", (name.strip(),))
        except Exception:
            raise HomeError("There's already a room with that name", 409) from None
        return self.core.storage.one("SELECT id, name, sort FROM home_rooms WHERE id=?", (rid,))

    def rename_room(self, rid: int, name: str) -> dict:
        if not self.core.storage.execute("UPDATE home_rooms SET name=? WHERE id=?", (name.strip(), rid)):
            raise HomeError("No such room", 404)
        return self.core.storage.one("SELECT id, name, sort FROM home_rooms WHERE id=?", (rid,))

    def delete_room(self, rid: int) -> None:
        self.core.storage.execute("UPDATE home_devices SET room_id=NULL WHERE room_id=?", (rid,))
        self.core.storage.execute("DELETE FROM home_rooms WHERE id=?", (rid,))

    # scenes
    def _check_actions(self, actions: list[dict]) -> list[dict]:
        out = []
        for act in actions:
            t = act.get("type", "set")
            if t == "set":
                row = self._device_row(act.get("device", ""))
                caps = json.loads(row["caps"])
                ch = {}
                for c, v in (act.get("changes") or {}).items():
                    if c not in caps:
                        raise HomeError(f"{row['custom_name'] or row['name']} doesn't have {c}")
                    try:
                        ch[c] = coerce(c, caps[c], v)
                    except ValueError as e:
                        raise HomeError(str(e)) from None
                if ch.get("lock") == "unlocked":
                    raise HomeError("Scenes and automations can lock doors but never unlock them")
                if not ch:
                    raise HomeError("Each step needs something to change")
                out.append({"type": "set", "device": row["id"], "changes": ch})
            elif t == "scene":
                if not self.core.storage.one("SELECT 1 AS x FROM home_scenes WHERE id=?", (act.get("scene"),)):
                    raise HomeError("No such scene", 404)
                out.append({"type": "scene", "scene": int(act["scene"])})
            elif t == "notify":
                out.append({"type": "notify", "title": str(act.get("title", "CLOAK HOME"))[:120]})
            elif t == "delay":
                out.append({"type": "delay", "seconds": max(1, min(int(act.get("seconds", 60)), 6 * 3600))})
            else:
                raise HomeError(f"Unknown step type {t}")
        if not out:
            raise HomeError("Add at least one step")
        return out

    def scenes(self) -> list[dict]:
        return [{**r, "actions": json.loads(r["actions"])} for r in
                self.core.storage.query("SELECT * FROM home_scenes ORDER BY name")]

    def save_scene(self, name: str, actions: list[dict], icon: str = "scene", sid: int | None = None) -> dict:
        acts = json.dumps(self._check_actions(actions))
        try:
            if sid is None:
                sid = self.core.storage.execute("INSERT INTO home_scenes (name, icon, actions) VALUES (?,?,?)", (name.strip(), icon, acts))
            elif not self.core.storage.execute("UPDATE home_scenes SET name=?, icon=?, actions=? WHERE id=?", (name.strip(), icon, acts, sid)):
                raise HomeError("No such scene", 404)
        except HomeError:
            raise
        except Exception:
            raise HomeError("There's already a scene with that name", 409) from None
        return next(s for s in self.scenes() if s["id"] == sid)

    def scene_from_current(self, name: str, device_ids: list[str]) -> dict:
        """Save how these devices are right now as a scene."""
        acts = []
        for did in device_ids:
            row = self._device_row(did)
            caps = json.loads(row["caps"])
            st = self.state.get(did, {})
            ch = {c: st[c] for c in ("power", "brightness", "color_temp", "color", "position", "target_temp", "mode", "fan_speed")
                  if c in caps and c in st and caps[c].get("writable")}
            if st.get("lock") == "locked" and "lock" in caps:
                ch["lock"] = "locked"
            if ch:
                acts.append({"type": "set", "device": did, "changes": ch})
        return self.save_scene(name, acts)

    async def activate_scene(self, p: Principal, sid: int, depth: int = 0) -> dict:
        row = self.core.storage.one("SELECT * FROM home_scenes WHERE id=?", (sid,))
        if row is None:
            raise HomeError("No such scene", 404)
        errors = await self._run_actions(p, json.loads(row["actions"]), depth)
        self.core.bus.publish("home.scene.activated", {"id": sid, "name": row["name"], "by": p.name})
        return {"scene": row["name"], "errors": errors}

    async def _run_actions(self, p: Principal, actions: list[dict], depth: int = 0) -> list[str]:
        errors: list[str] = []
        results = []
        for act in actions:
            t = act["type"]
            if t == "set":
                results.append(self.set(p, act["device"], act["changes"], allow_unlock=False))
                continue
            if results:      # devices in a run go out together; a delay or sub-scene waits for them
                errors += [str(r) for r in await asyncio.gather(*results, return_exceptions=True) if isinstance(r, Exception)]
                results = []
            if t == "scene" and depth < 3:
                errors += (await self.activate_scene(p, act["scene"], depth + 1))["errors"]
            elif t == "notify" and "notify" in self.core.modules:
                self.core.modules["notify"].create("home", act["title"])
            elif t == "delay":
                await asyncio.sleep(act["seconds"])
        if results:
            errors += [str(r) for r in await asyncio.gather(*results, return_exceptions=True) if isinstance(r, Exception)]
        return errors

    def delete_scene(self, sid: int) -> None:
        self.core.storage.execute("DELETE FROM home_scenes WHERE id=?", (sid,))

    # automations
    def _check_trigger(self, t: dict) -> dict:
        if t.get("type") == "time":
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(t.get("at", ""))):
                raise HomeError("Time must be HH:MM")
            days = sorted({int(d) for d in t.get("days", range(7)) if 0 <= int(d) <= 6}) or list(range(7))
            return {"type": "time", "at": t["at"], "days": days}
        if t.get("type") == "device":
            row = self._device_row(t.get("device", ""))
            caps = json.loads(row["caps"])
            if t.get("cap") not in caps:
                raise HomeError(f"That device doesn't report {t.get('cap')}")
            op = t.get("op", "eq")
            if op not in OPS:
                raise HomeError("op must be eq, above, below or changes")
            return {"type": "device", "device": row["id"], "cap": t["cap"], "op": op, "value": t.get("value")}
        raise HomeError("A trigger is a time or a device change")

    def _check_conditions(self, conds: list[dict]) -> list[dict]:
        out = []
        for c in conds or []:
            if c.get("type") == "time_between":
                for k in ("after", "before"):
                    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(c.get(k, ""))):
                        raise HomeError("Times must be HH:MM")
                out.append({"type": "time_between", "after": c["after"], "before": c["before"]})
            elif c.get("type") == "device":
                t = self._check_trigger({**c, "type": "device"})
                if t["op"] == "changes":
                    raise HomeError("A condition compares a value (eq, above, below)")
                out.append(t)
            else:
                raise HomeError("Unknown condition")
        return out

    def automations(self) -> list[dict]:
        return [{**r, "enabled": bool(r["enabled"]), "trigger": json.loads(r["trigger"]),
                 "conditions": json.loads(r["conditions"]), "actions": json.loads(r["actions"])}
                for r in self.core.storage.query("SELECT * FROM home_automations ORDER BY name")]

    def save_automation(self, name: str, trigger: dict, actions: list[dict], conditions: list[dict] | None = None,
                        enabled: bool = True, aid: int | None = None) -> dict:
        vals = (name.strip(), int(enabled), json.dumps(self._check_trigger(trigger)),
                json.dumps(self._check_conditions(conditions or [])), json.dumps(self._check_actions(actions)))
        if aid is None:
            aid = self.core.storage.execute("INSERT INTO home_automations (name, enabled, trigger, conditions, actions) VALUES (?,?,?,?,?)", vals)
        elif not self.core.storage.execute("UPDATE home_automations SET name=?, enabled=?, trigger=?, conditions=?, actions=? WHERE id=?", (*vals, aid)):
            raise HomeError("No such automation", 404)
        return next(a for a in self.automations() if a["id"] == aid)

    def enable_automation(self, aid: int, enabled: bool) -> None:
        if not self.core.storage.execute("UPDATE home_automations SET enabled=? WHERE id=?", (int(enabled), aid)):
            raise HomeError("No such automation", 404)

    def delete_automation(self, aid: int) -> None:
        self.core.storage.execute("DELETE FROM home_automations WHERE id=?", (aid,))

    @staticmethod
    def _compare(op: str, want: Any, value: Any) -> bool:
        if value is None:
            return False
        if op == "eq":
            return value == want or str(value).lower() == str(want).lower()
        try:
            return float(value) > float(want) if op == "above" else float(value) < float(want)
        except (TypeError, ValueError):
            return False

    def _conditions_ok(self, conds: list[dict], now: datetime) -> bool:
        hm = now.strftime("%H:%M")
        for c in conds:
            if c["type"] == "time_between":
                a, b = c["after"], c["before"]
                inside = a <= hm < b if a <= b else hm >= a or hm < b    # e.g. 22:00-06:00 crosses midnight
                if not inside:
                    return False
            elif c["type"] == "device":
                if not self._compare(c["op"], c["value"], self.state.get(c["device"], {}).get(c["cap"])):
                    return False
        return True

    def check_device_triggers(self, did: str, old: dict, new: dict, changes: dict) -> None:
        for a in self.automations():
            t = a["trigger"]
            if not a["enabled"] or t["type"] != "device" or t["device"] != did or t["cap"] not in changes:
                continue
            before, after = old.get(t["cap"]), new.get(t["cap"])
            if t["op"] == "changes":
                hit = before != after or t["cap"] == "button"
            else:
                hit = self._compare(t["op"], t["value"], after) and not self._compare(t["op"], t["value"], before)
                if t["cap"] == "button":
                    hit = self._compare("eq", t["value"], after)
            if hit:
                self._fire(a)

    def _fire(self, a: dict) -> None:
        if not self._conditions_ok(a["conditions"], datetime.now()):
            return
        self.core.storage.execute("UPDATE home_automations SET last_run=datetime('now','localtime') WHERE id=?", (a["id"],))
        self.core.bus.publish("home.automation.ran", {"id": a["id"], "name": a["name"]})
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        loop.create_task(self._run_automation(a))

    async def _run_automation(self, a: dict) -> None:
        errors = await self._run_actions(AUTOMATION, a["actions"])
        if errors and "notify" in self.core.modules:
            self.core.modules["notify"].create("home", f"“{a['name']}” didn't finish", "; ".join(errors)[:300])

    def check_time_triggers(self, now: datetime) -> None:
        stamp = now.strftime("%Y-%m-%d %H:%M")
        for a in self.automations():
            t = a["trigger"]
            if a["enabled"] and t["type"] == "time" and t["at"] == now.strftime("%H:%M") and now.weekday() in t["days"]:
                key = f"{a['id']}@{stamp}"
                if key not in self._fired:
                    self._fired.add(key)
                    self._fire(a)
        if len(self._fired) > 500:
            self._fired = {k for k in self._fired if k.endswith(stamp)}

    async def run_clock(self) -> None:
        n = 0
        while True:
            self.check_time_triggers(datetime.now())
            n += 1
            if n % 20 == 0:
                self.save_states()
            await asyncio.sleep(15)

    # ------------------------------------------------------------------
    # Finding devices by what people call them (voice and AI)
    # ------------------------------------------------------------------
    KIND_WORDS = {"light": "light", "lights": "light", "lamp": "light", "lamps": "light", "bulb": "light",
                  "bulbs": "light", "plug": "plug", "plugs": "plug", "switch": "plug", "switches": "plug",
                  "fan": "fan", "fans": "fan", "blind": "cover", "blinds": "cover", "shade": "cover",
                  "shades": "cover", "curtains": "cover", "curtain": "cover", "lock": "lock", "locks": "lock",
                  "thermostat": "thermostat", "heating": "thermostat", "heat": "thermostat", "speaker": "speaker",
                  "headphones": "speaker", "sensor": "sensor", "sensors": "sensor"}

    def resolve(self, target: str) -> list[dict]:
        words = [w for w in re.findall(r"[a-z0-9']+", target.lower()) if w not in ("the", "my", "all", "in", "a", "of")]
        devs = self.devices()
        if not words:
            return []
        q = " ".join(words)
        exact = [d for d in devs if d["name"].lower() == q
                 or f"{(d['room'] or '').lower()} {d['name'].lower()}".strip() == q]
        if exact:
            return exact
        rooms = {r["name"].lower(): r["id"] for r in self.rooms()}
        room_id = None
        for rname, rid in sorted(rooms.items(), key=lambda x: -len(x[0])):
            if rname in q:
                room_id, q = rid, q.replace(rname, " ").strip()
                break
        rest = [w for w in q.split() if w]
        kind = None
        if rest and rest[-1] in self.KIND_WORDS:
            kind = self.KIND_WORDS[rest[-1]]
        pool = [d for d in devs if room_id is None or d["room_id"] == room_id]
        named = [d for d in pool if rest and all(w in d["name"].lower() for w in rest)]
        if named:
            return named
        if kind:
            others = [w for w in rest[:-1]]
            return [d for d in pool if d["kind"] == kind and all(w in d["name"].lower() for w in others)]
        if room_id is not None and not rest:
            return pool
        if len(rest) == 1:
            return [d for d in pool if rest[0] in d["name"].lower()]
        return []


# ---------------------------------------------------------------------------
# HTTP API
# ---------------------------------------------------------------------------
router = APIRouter(prefix="/home", tags=["home"])


def _home(core: Core) -> Home:
    return core.modules["home"]


def _http(e: HomeError) -> HTTPException:
    return HTTPException(e.status, str(e))


class SetIn(BaseModel):
    changes: dict[str, Any]
    pin: str | None = Field(default=None, max_length=12)


class EditIn(BaseModel):
    name: str | None = Field(default=None, max_length=60)
    room_id: int | None = None
    clear_room: bool = False
    favorite: bool | None = None


class NameIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class SceneIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    icon: str = Field(default="scene", max_length=20)
    actions: list[dict] | None = None
    from_devices: list[str] | None = None


class AutomationIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    trigger: dict
    conditions: list[dict] = []
    actions: list[dict]
    enabled: bool = True


class EnableIn(BaseModel):
    enabled: bool


@router.get("")
def overview(p: Principal = Depends(require("home:read")), core: Core = Depends(get_core)):
    h = _home(core)
    return {"devices": h.devices(), "rooms": h.rooms(), "scenes": h.scenes(), "protocols": h.protocols(),
            "discovered": len([d for d in h.discovered.values() if d["addable"]])}


@router.get("/capabilities")
def capabilities(p: Principal = Depends(require("home:read"))):
    return CAPABILITIES


@router.get("/devices/{did}")
def device(did: str, p: Principal = Depends(require("home:read")), core: Core = Depends(get_core)):
    d = _home(core).get(did)
    if d is None:
        raise HTTPException(404, "No such device")
    return d


@router.post("/devices/{did}/set")
async def set_device(did: str, body: SetIn, p: Principal = Depends(require("home:control")),
                     core: Core = Depends(get_core)):
    try:
        return await _home(core).set(p, did, body.changes, body.pin)
    except HomeError as e:
        raise _http(e) from None


@router.patch("/devices/{did}")
def edit_device(did: str, body: EditIn, p: Principal = Depends(require("home:admin")), core: Core = Depends(get_core)):
    try:
        room: Any = None if body.clear_room else (body.room_id if body.room_id is not None else "keep")
        return _home(core).edit(did, body.name, room, body.favorite)
    except HomeError as e:
        raise _http(e) from None


@router.delete("/devices/{did}", status_code=204)
async def delete_device(did: str, p: Principal = Depends(require("home:admin")), core: Core = Depends(get_core)):
    try:
        await _home(core).remove(did)
    except HomeError as e:
        raise _http(e) from None


@router.get("/discovered")
def discovered(p: Principal = Depends(require("home:read")), core: Core = Depends(get_core)):
    return _home(core).discovered_list()


@router.post("/discovered/{did}/add")
def add_discovered(did: str, p: Principal = Depends(require("home:admin")), core: Core = Depends(get_core)):
    try:
        return _home(core).add_discovered(did)
    except HomeError as e:
        raise _http(e) from None


@router.delete("/discovered/{did}", status_code=204)
def dismiss_discovered(did: str, p: Principal = Depends(require("home:admin")), core: Core = Depends(get_core)):
    _home(core).discovered.pop(did, None)


@router.post("/pair/{protocol}")
async def pair(protocol: str, body: dict, p: Principal = Depends(require("home:admin")), core: Core = Depends(get_core)):
    try:
        return await _home(core).pair(protocol, body)
    except HomeError as e:
        raise _http(e) from None


@router.get("/pairing")
def pairing(p: Principal = Depends(require("home:read")), core: Core = Depends(get_core)):
    return list(_home(core).pairing.values())


@router.get("/rooms")
def rooms(p: Principal = Depends(require("home:read")), core: Core = Depends(get_core)):
    return _home(core).rooms()


@router.post("/rooms", status_code=201)
def add_room(body: NameIn, p: Principal = Depends(require("home:admin")), core: Core = Depends(get_core)):
    try:
        return _home(core).add_room(body.name)
    except HomeError as e:
        raise _http(e) from None


@router.patch("/rooms/{rid}")
def rename_room(rid: int, body: NameIn, p: Principal = Depends(require("home:admin")), core: Core = Depends(get_core)):
    try:
        return _home(core).rename_room(rid, body.name)
    except HomeError as e:
        raise _http(e) from None


@router.delete("/rooms/{rid}", status_code=204)
def delete_room(rid: int, p: Principal = Depends(require("home:admin")), core: Core = Depends(get_core)):
    _home(core).delete_room(rid)


@router.get("/scenes")
def scenes(p: Principal = Depends(require("home:read")), core: Core = Depends(get_core)):
    return _home(core).scenes()


@router.post("/scenes", status_code=201)
def add_scene(body: SceneIn, p: Principal = Depends(require("home:admin")), core: Core = Depends(get_core)):
    try:
        if body.from_devices:
            return _home(core).scene_from_current(body.name, body.from_devices)
        return _home(core).save_scene(body.name, body.actions or [], body.icon)
    except HomeError as e:
        raise _http(e) from None


@router.put("/scenes/{sid}")
def edit_scene(sid: int, body: SceneIn, p: Principal = Depends(require("home:admin")), core: Core = Depends(get_core)):
    try:
        return _home(core).save_scene(body.name, body.actions or [], body.icon, sid)
    except HomeError as e:
        raise _http(e) from None


@router.delete("/scenes/{sid}", status_code=204)
def delete_scene(sid: int, p: Principal = Depends(require("home:admin")), core: Core = Depends(get_core)):
    _home(core).delete_scene(sid)


@router.post("/scenes/{sid}/activate")
async def activate_scene(sid: int, p: Principal = Depends(require("home:control")), core: Core = Depends(get_core)):
    try:
        return await _home(core).activate_scene(p, sid)
    except HomeError as e:
        raise _http(e) from None


@router.get("/automations")
def automations(p: Principal = Depends(require("home:read")), core: Core = Depends(get_core)):
    return _home(core).automations()


@router.post("/automations", status_code=201)
def add_automation(body: AutomationIn, p: Principal = Depends(require("home:admin")), core: Core = Depends(get_core)):
    try:
        return _home(core).save_automation(body.name, body.trigger, body.actions, body.conditions, body.enabled)
    except HomeError as e:
        raise _http(e) from None


@router.put("/automations/{aid}")
def edit_automation(aid: int, body: AutomationIn, p: Principal = Depends(require("home:admin")),
                    core: Core = Depends(get_core)):
    try:
        return _home(core).save_automation(body.name, body.trigger, body.actions, body.conditions, body.enabled, aid)
    except HomeError as e:
        raise _http(e) from None


@router.patch("/automations/{aid}")
def enable_automation(aid: int, body: EnableIn, p: Principal = Depends(require("home:admin")),
                      core: Core = Depends(get_core)):
    try:
        _home(core).enable_automation(aid, body.enabled)
    except HomeError as e:
        raise _http(e) from None
    return {"id": aid, "enabled": body.enabled}


@router.delete("/automations/{aid}", status_code=204)
def delete_automation(aid: int, p: Principal = Depends(require("home:admin")), core: Core = Depends(get_core)):
    _home(core).delete_automation(aid)
