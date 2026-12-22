"""Zigbee through Zigbee2MQTT.

Zigbee2MQTT (Z2M) drives the USB Zigbee coordinator and publishes every
device's "exposes": a machine-readable list of what it can do. That list is
what lets CLOAK recognise features automatically for the 4,000+ devices Z2M
supports, without CLOAK knowing each model.

Topics used (Z2M 2.x, base topic "zigbee2mqtt"):
  zigbee2mqtt/bridge/state            {"state": "online"}
  zigbee2mqtt/bridge/devices          full device list with definitions
  zigbee2mqtt/bridge/event            device_joined / device_interview / device_leave
  zigbee2mqtt/<friendly_name>         device state
  zigbee2mqtt/<friendly_name>/availability
  zigbee2mqtt/<friendly_name>/set     commands
  zigbee2mqtt/bridge/request/permit_join   {"time": seconds}
  zigbee2mqtt/bridge/request/device/remove {"id": ieee}
"""
from __future__ import annotations

import json
from typing import Any

from ..model import DeviceInfo, cap, hex_to_hs, kind_for, kelvin_to_mired, mired_to_kelvin, xy_to_hex
from ..mqtt import MqttLink
from .base import Adapter, AdapterError

BASE = "zigbee2mqtt"

# Z2M property -> (CLOAK capability, kind of conversion)
SENSORS = {
    "temperature": "temperature", "local_temperature": "temperature", "humidity": "humidity",
    "illuminance": "illuminance", "illuminance_lux": "illuminance", "co2": "co2",
    "power": "power_w", "energy": "energy_kwh", "battery": "battery",
    "occupancy": "motion", "presence": "motion", "contact": "contact", "water_leak": "leak",
    "smoke": "smoke",
}


def map_exposes(exposes: list[dict]) -> tuple[dict[str, dict], dict[str, Any]]:
    """Z2M exposes -> (CLOAK capabilities, how to talk to each one).

    Only features without an endpoint (or the first endpoint) are mapped; a
    multi-gang switch appears with its first gang. See DEVELOPMENT_STATUS.md.
    """
    caps: dict[str, dict] = {}
    how: dict[str, Any] = {}
    seen_endpoints: set[str] = set()

    def feature(f: dict, parent: str | None = None):
        ep = f.get("endpoint")
        if ep:
            if seen_endpoints and ep not in seen_endpoints:
                return
            seen_endpoints.add(ep)
        prop, name = f.get("property", f.get("name")), f.get("name")
        writable = bool(f.get("access", 0) & 2)
        if parent in ("light", "switch") and name == "state":
            caps["power"] = cap("power")
            how["power"] = {"prop": prop, "on": f.get("value_on", "ON"), "off": f.get("value_off", "OFF")}
        elif name == "brightness":
            caps["brightness"] = cap("brightness")
            how["brightness"] = {"prop": prop, "max": f.get("value_max", 254)}
        elif name == "color_temp":
            lo, hi = f.get("value_min", 153), f.get("value_max", 500)
            caps["color_temp"] = cap("color_temp", min=mired_to_kelvin(hi), max=mired_to_kelvin(lo))
            how["color_temp"] = {"prop": prop}
        elif name in ("color_xy", "color_hs"):
            caps["color"] = cap("color")
            how["color"] = {"prop": "color", "mode": name}
        elif parent == "lock" and name == "state":
            caps["lock"] = cap("lock")
            how["lock"] = {"prop": prop, "on": f.get("value_on", "LOCK"), "off": f.get("value_off", "UNLOCK")}
        elif parent == "lock" and name == "lock_state":
            how["lock_state"] = {"prop": prop}
        elif parent == "climate" and name in ("occupied_heating_setpoint", "current_heating_setpoint"):
            caps["target_temp"] = cap("target_temp", min=f.get("value_min", 5), max=f.get("value_max", 35),
                                      step=f.get("value_step", 0.5))
            how["target_temp"] = {"prop": prop}
        elif parent == "climate" and name == "system_mode":
            opts = [v for v in f.get("values", []) if v in ("off", "heat", "cool", "auto")]
            caps["mode"] = cap("mode", options=opts or ["off", "heat"])
            how["mode"] = {"prop": prop}
        elif parent == "cover" and name == "position":
            caps["position"] = cap("position")
            how["position"] = {"prop": prop}
        elif parent == "cover" and name == "state":
            caps["cover"] = cap("cover")
            how["cover"] = {"prop": prop}
        elif parent == "fan" and name == "mode":
            caps["fan_speed"] = cap("fan_speed")
            how["fan_speed"] = {"prop": prop, "values": f.get("values", [])}
        elif name == "action":
            caps["button"] = cap("button", options=f.get("values", []))
            how["button"] = {"prop": prop}
        elif name in SENSORS:
            c = SENSORS[name]
            caps[c] = cap(c)
            how[c] = {"prop": prop, "invert": name == "contact"}   # Z2M contact=true means closed
        elif parent is None and name == "state" and f.get("type") == "binary" and writable:
            caps["power"] = cap("power")
            how["power"] = {"prop": prop, "on": f.get("value_on", "ON"), "off": f.get("value_off", "OFF")}

    for e in exposes or []:
        if e.get("features"):
            for f in e["features"]:
                feature(f, e.get("type"))
        else:
            feature(e, None)
    return caps, how


def state_from_z2m(how: dict, payload: dict) -> dict:
    s: dict[str, Any] = {}
    for c, h in how.items():
        prop = h.get("prop")
        if prop not in payload:
            continue
        v = payload[prop]
        if c == "power":
            s["power"] = v == h["on"]
        elif c == "brightness":
            s["brightness"] = round(v / h["max"] * 100)
        elif c == "color_temp" and isinstance(v, (int, float)):
            s["color_temp"] = mired_to_kelvin(v)
        elif c == "color" and isinstance(v, dict):
            if "x" in v:
                s["color"] = xy_to_hex(v["x"], v["y"])
            elif "hue" in v:
                from ..model import hs_to_hex
                s["color"] = hs_to_hex(v["hue"], v.get("saturation", 100))
        elif c == "lock_state":
            s["lock"] = "locked" if v == "locked" else "unlocked"
        elif c == "lock" and "lock" not in s:
            s["lock"] = "locked" if v == h["on"] else "unlocked"
        elif c == "cover":
            pass   # OPEN/CLOSE/STOP is a command; position carries the state
        elif c == "fan_speed":
            vals = _speeds(h)
            s["fan_speed"] = 0 if v == "off" else round((vals.index(v) + 1) / len(vals) * 100) if v in vals else 100
        elif c == "button":
            if v:
                s["button"] = v
        elif h.get("invert"):
            s[c] = not v
        else:
            s[c] = v
    return s


def _speeds(h: dict) -> list[str]:
    return [x for x in h.get("values", []) if x not in ("auto", "smart", "on", "off")]


def z2m_command(how: dict, changes: dict) -> dict:
    out: dict[str, Any] = {}
    for c, v in changes.items():
        h = how.get(c)
        if h is None:
            raise AdapterError(f"This device doesn't support {c}")
        if c == "power":
            out[h["prop"]] = h["on"] if v else h["off"]
        elif c == "brightness":
            out[h["prop"]] = round(v / 100 * h["max"])
        elif c == "color_temp":
            out[h["prop"]] = kelvin_to_mired(v)
        elif c == "color":
            if h.get("mode") == "color_hs":
                hue, sat = hex_to_hs(v)
                out["color"] = {"hue": hue, "saturation": sat}
            else:
                out["color"] = {"hex": v}
        elif c == "lock":
            out[h["prop"]] = h["on"] if v == "locked" else h["off"]
        elif c == "cover":
            out[h["prop"]] = v.upper()
        elif c == "fan_speed":
            vals = _speeds(h)
            if v <= 0:
                out[h["prop"]] = "off"
            elif not vals:
                out[h["prop"]] = "on"
            else:
                out[h["prop"]] = vals[max(0, -(-int(v) * len(vals) // 100) - 1)]
        else:
            out[h["prop"]] = v
    return out


class ZigbeeAdapter(Adapter):
    protocol = "zigbee"
    label = "Zigbee"
    pair_kind = "permit"
    service_hint = "No Zigbee adapter found. Plug in a USB Zigbee adapter and CLOAK starts Zigbee by itself."

    def __init__(self, hub, link: MqttLink | None = None):
        super().__init__(hub)
        self.link = link or MqttLink()
        self.devices: dict[str, dict] = {}       # ieee -> {"name": friendly, "how": ...}
        self.by_name: dict[str, str] = {}        # friendly name -> ieee
        self.permit_until = 0.0

    async def run(self) -> None:
        await self.link.connect(self.on_message, [f"{BASE}/#"])
        self.detail = "waiting for Zigbee2MQTT"
        try:
            reason = await self.link.wait_closed()
            raise ConnectionError(f"MQTT connection lost ({reason})")
        finally:
            await self.link.close()

    # Message handling is synchronous so tests can feed messages directly.
    def on_message(self, topic: str, payload: bytes) -> None:
        if not topic.startswith(BASE + "/"):
            return
        rest = topic[len(BASE) + 1:]
        try:
            data = json.loads(payload) if payload else None
        except ValueError:
            data = payload.decode(errors="replace")
        if rest == "bridge/state":
            online = (data.get("state") if isinstance(data, dict) else data) == "online"
            self.state = "connected" if online else "not_running"
            self.detail = "" if online else "Zigbee2MQTT is offline (is the USB Zigbee adapter plugged in?)"
            if not online:
                self.hub.mark_protocol_unavailable(self.protocol)
        elif rest == "bridge/devices" and isinstance(data, list):
            self._devices(data)
        elif rest == "bridge/info" and isinstance(data, dict):
            self.permit_until = 0 if not data.get("permit_join") else self.permit_until
        elif rest == "bridge/event" and isinstance(data, dict):
            if data.get("type") == "device_joined":
                self.hub.pairing_progress(self.protocol, "Device joined, finding out what it can do…")
            elif data.get("type") == "device_leave":
                ieee = (data.get("data") or {}).get("ieee_address")
                if ieee:
                    self.hub.forget(self.protocol, ieee)
        elif rest.startswith("bridge/"):
            return
        elif rest.endswith("/availability"):
            ieee = self.by_name.get(rest[: -len("/availability")])
            if ieee:
                st = data.get("state") if isinstance(data, dict) else data
                self.hub.set_available(f"{self.protocol}:{ieee}", st == "online")
        elif "/" not in rest and isinstance(data, dict):
            ieee = self.by_name.get(rest)
            if ieee:
                self.hub.update_state(f"{self.protocol}:{ieee}", state_from_z2m(self.devices[ieee]["how"], data))

    def _devices(self, devices: list[dict]) -> None:
        current = set()
        for d in devices:
            if d.get("type") == "Coordinator" or not d.get("definition"):
                continue                       # not interviewed yet, or the USB stick itself
            ieee, friendly = d["ieee_address"], d["friendly_name"]
            caps, how = map_exposes(d["definition"].get("exposes", []))
            self.devices[ieee] = {"name": friendly, "how": how}
            self.by_name[friendly] = ieee
            current.add(ieee)
            defn = d["definition"]
            self.hub.upsert(DeviceInfo(
                protocol=self.protocol, native_id=ieee, name=defn.get("description") or friendly,
                manufacturer=defn.get("vendor", ""), model=defn.get("model", ""), caps=caps,
                kind=kind_for(caps)))
        self.hub.sync_protocol(self.protocol, current)

    async def set(self, native_id: str, changes: dict) -> None:
        self.require_connected()
        d = self.devices.get(native_id)
        if d is None:
            raise AdapterError("Zigbee2MQTT doesn't know this device any more")
        self.link.publish(f"{BASE}/{d['name']}/set", z2m_command(d["how"], changes))

    async def pair(self, params: dict) -> dict:
        self.require_connected()
        seconds = max(0, min(int(params.get("seconds", 180)), 254))
        self.link.publish(f"{BASE}/bridge/request/permit_join", {"time": seconds})
        return {"status": "listening" if seconds else "stopped", "seconds": seconds,
                "instructions": "Put the device in pairing mode now. Most bulbs pair after being switched "
                                "off and on 5 times; sensors and buttons usually have a small reset button "
                                "to hold for 5 seconds."}

    async def remove(self, native_id: str) -> None:
        if self.state == "connected":
            self.link.publish(f"{BASE}/bridge/request/device/remove", {"id": native_id, "force": False})
