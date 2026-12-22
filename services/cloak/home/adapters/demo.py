"""SIMULATED devices for development and screenshots only.

Turned on with CLOAK_HOME_DEMO=1 (never in the image). Every device is listed under
the protocol "Demo (simulated)" so nobody mistakes it for real hardware.
"""
from __future__ import annotations

import asyncio

from ..model import DeviceInfo, cap
from .base import Adapter

DEVICES = [
    ("lamp", "Floor lamp", ["power", "brightness", "color", "color_temp"], {"power": True, "brightness": 70, "color_temp": 2700}, "Living room"),
    ("ceiling", "Ceiling lights", ["power", "brightness"], {"power": False, "brightness": 100}, "Living room"),
    ("tv-strip", "TV backlight", ["power", "brightness", "color"], {"power": True, "brightness": 40, "color": "#8a2be2"}, "Living room"),
    ("thermo", "Thermostat", ["temperature", "target_temp", "mode", "humidity"], {"temperature": 20.5, "target_temp": 21, "mode": "heat", "humidity": 44}, "Living room"),
    ("pendant", "Kitchen pendants", ["power", "brightness"], {"power": True, "brightness": 85}, "Kitchen"),
    ("kettle", "Kettle plug", ["power", "power_w", "energy_kwh"], {"power": False, "power_w": 0, "energy_kwh": 12.4}, "Kitchen"),
    ("leak", "Sink leak sensor", ["leak", "battery"], {"leak": False, "battery": 88}, "Kitchen"),
    ("front", "Front door", ["lock", "battery"], {"lock": "locked", "battery": 76}, "Hallway"),
    ("hall-pir", "Hall motion", ["motion", "illuminance", "battery"], {"motion": False, "illuminance": 35, "battery": 92}, "Hallway"),
    ("door", "Back door sensor", ["contact", "battery"], {"contact": False, "battery": 64}, "Hallway"),
    ("blinds", "Bedroom blinds", ["position", "cover"], {"position": 100}, "Bedroom"),
    ("bedside", "Bedside lamp", ["power", "brightness", "color_temp"], {"power": False, "brightness": 30, "color_temp": 2200}, "Bedroom"),
    ("fan", "Ceiling fan", ["power", "fan_speed"], {"power": False, "fan_speed": 50}, "Bedroom"),
    ("headphones", "WH-1000XM5", ["connected", "battery"], {"connected": True, "battery": 80}, None),  # kind set below
]


class DemoAdapter(Adapter):
    protocol = "demo"
    label = "Demo (simulated)"

    async def run(self) -> None:
        rooms = {r["name"]: r["id"] for r in self.hub.rooms()}
        for nid, name, caps, state, room in DEVICES:
            first = not self.hub.has(f"demo:{nid}")
            self.hub.upsert(DeviceInfo("demo", nid, name, {c: cap(c) for c in caps}, manufacturer="Simulated", state=state,
                                       kind="speaker" if nid == "headphones" else None))
            if first and room:
                self.hub.edit(f"demo:{nid}", room_id=rooms.get(room), favorite=nid in ("lamp", "front", "thermo", "pendant"))
        if not self.hub.scenes():
            self.hub.save_scene("Movie night", [{"device": "demo:lamp", "changes": {"brightness": 15, "color_temp": 2200}},
                                                {"device": "demo:ceiling", "changes": {"power": False}},
                                                {"device": "demo:tv-strip", "changes": {"power": True, "color": "#1f5bff"}}])
            self.hub.save_scene("Good night", [{"device": "demo:front", "changes": {"lock": "locked"}},
                                               {"device": "demo:lamp", "changes": {"power": False}},
                                               {"device": "demo:pendant", "changes": {"power": False}}])
        self.state = "connected"
        while True:
            await asyncio.sleep(30)

    async def set(self, native_id: str, changes: dict) -> None:
        ch = dict(changes)
        if ch.pop("cover", None) is not None:
            ch["position"] = 100 if changes["cover"] == "open" else 0 if changes["cover"] == "close" else None
            ch = {k: v for k, v in ch.items() if v is not None}
        self.hub.update_state(f"demo:{native_id}", ch)
