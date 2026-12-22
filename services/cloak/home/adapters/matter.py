"""Matter through the open-source Matter server (python-matter-server, ws://127.0.0.1:5580/ws).

Matter devices are described by standard clusters on each endpoint (On/Off,
Level Control, Door Lock, Thermostat…), so features are recognised the same
way for every brand. Bridges (Hue, Aqara, SwitchBot…) appear as one device
per bridged endpoint.

Matter over Wi-Fi and Ethernet works directly. Matter over Thread also needs
a Thread border router on the network; see os/smart-home/README.md.
"""
from __future__ import annotations

import asyncio
import os
from typing import Any

from ..model import DeviceInfo, cap, hex_to_hs, hs_to_hex, kelvin_to_mired, kind_for, mired_to_kelvin, xy_to_hex
from ..wsrpc import RpcError, WsRpc, default_connect
from .base import Adapter, AdapterError

ONOFF, LEVEL, COLOR, LOCK, THERMO, COVER, FAN = 6, 8, 768, 257, 513, 258, 514
TEMP, HUM, LUX, OCC, BOOL, CO2, SMOKE, POWERSRC, EPOWER, EENERGY = 1026, 1029, 1024, 1030, 69, 1037, 92, 47, 144, 145
DESCRIPTOR, BASIC, BRIDGED = 29, 40, 57
LEAK_DEVICE_TYPES = {0x0043}          # Water Leak Detector uses Boolean State "true = leak"
MODE_TO = {0: "off", 1: "auto", 3: "cool", 4: "heat"}


def _eps(attrs: dict) -> dict[int, set[int]]:
    eps: dict[int, set[int]] = {}
    for path in attrs:
        ep, cl, _ = path.split("/")
        eps.setdefault(int(ep), set()).add(int(cl))
    return eps


def map_endpoints(attrs: dict, endpoints: list[int]) -> tuple[dict, dict]:
    """Capabilities offered by these endpoints, and where each one lives."""
    caps: dict[str, dict] = {}
    where: dict[str, dict] = {}
    eps = _eps(attrs)

    def a(ep, cl, at, default=None):
        return attrs.get(f"{ep}/{cl}/{at}", default)

    for ep in endpoints:
        cls = eps.get(ep, set())
        types = {d.get("0") if isinstance(d, dict) else None for d in (a(ep, DESCRIPTOR, 0) or [])}

        def add(name, **kw):
            if name not in caps:
                caps[name] = cap(name, **{k: v for k, v in kw.items() if k != "_w"})
                where[name] = {"ep": ep, **kw.get("_w", {})}

        if ONOFF in cls and COVER not in cls:
            add("power")
        if LEVEL in cls and ONOFF in cls and COVER not in cls and FAN not in cls:
            add("brightness")
        if COLOR in cls:
            feats = a(ep, COLOR, 16394, 0) or 0
            if feats & 0x10:
                lo, hi = a(ep, COLOR, 16395, 153) or 153, a(ep, COLOR, 16396, 500) or 500
                add("color_temp", min=mired_to_kelvin(hi), max=mired_to_kelvin(lo))
            if feats & 0x01 or feats & 0x08:
                add("color", _w={"hs": bool(feats & 0x01)})
        if LOCK in cls:
            add("lock")
        if THERMO in cls:
            add("temperature")
            add("target_temp")
            add("mode", options=["off", "heat", "cool", "auto"])
        if COVER in cls:
            add("position")
            add("cover")
        if FAN in cls:
            add("fan_speed")
        if TEMP in cls:
            add("temperature")
        if HUM in cls:
            add("humidity")
        if LUX in cls:
            add("illuminance")
        if OCC in cls:
            add("motion")
        if CO2 in cls:
            add("co2")
        if SMOKE in cls:
            add("smoke")
        if BOOL in cls:
            add("leak" if types & LEAK_DEVICE_TYPES else "contact")
        if POWERSRC in cls and a(ep, POWERSRC, 12) is not None:
            add("battery")
        if EPOWER in cls:
            add("power_w")
        if EENERGY in cls:
            add("energy_kwh")
    if POWERSRC in eps.get(0, set()) and attrs.get("0/47/12") is not None and "battery" not in caps:
        caps["battery"] = cap("battery"); where["battery"] = {"ep": 0}
    return caps, where


def read_state(attrs: dict, where: dict) -> dict:
    s: dict[str, Any] = {}

    def a(c, cl, at):
        return attrs.get(f"{where[c]['ep']}/{cl}/{at}")

    def put(k, v):
        if v is not None:
            s[k] = v

    for c in where:
        if c == "power":
            put(c, a(c, ONOFF, 0))
        elif c == "brightness":
            v = a(c, LEVEL, 0)
            put(c, None if v is None else round(v / 254 * 100))
        elif c == "color_temp":
            v = a(c, COLOR, 7)
            put(c, mired_to_kelvin(v) if v else None)
        elif c == "color":
            if where[c].get("hs"):
                h, sat = a(c, COLOR, 0), a(c, COLOR, 1)
                put(c, hs_to_hex(h / 254 * 360, sat / 254 * 100) if h is not None and sat is not None else None)
            else:
                x, y = a(c, COLOR, 3), a(c, COLOR, 4)
                put(c, xy_to_hex(x / 65536, y / 65536) if x is not None and y else None)
        elif c == "lock":
            v = a(c, LOCK, 0)
            put(c, None if v is None else "locked" if v == 1 else "unlocked")
        elif c == "temperature":
            v = a(c, THERMO, 0) if a(c, THERMO, 0) is not None else a(c, TEMP, 0)
            put(c, None if v is None else round(v / 100, 1))
        elif c == "target_temp":
            mode = a(c, THERMO, 28)
            v = a(c, THERMO, 17 if mode == 3 else 18)
            put(c, None if v is None else round(v / 100, 1))
        elif c == "mode":
            v = a(c, THERMO, 28)
            put(c, MODE_TO.get(v) if v is not None else None)
        elif c == "position":
            v = a(c, COVER, 14)
            put(c, None if v is None else round(100 - v / 100))      # Matter: 0 = open, 10000 = closed
        elif c == "fan_speed":
            v = a(c, FAN, 3) if a(c, FAN, 3) is not None else a(c, FAN, 2)
            put(c, v)
        elif c == "humidity":
            v = a(c, HUM, 0)
            put(c, None if v is None else round(v / 100))
        elif c == "illuminance":
            v = a(c, LUX, 0)
            put(c, None if not v else round(10 ** ((v - 1) / 10000)))
        elif c == "motion":
            v = a(c, OCC, 0)
            put(c, None if v is None else bool(v & 1))
        elif c == "contact":
            v = a(c, BOOL, 0)
            put(c, None if v is None else not v)                       # true = contact made = closed
        elif c == "leak":
            put(c, a(c, BOOL, 0))
        elif c == "co2":
            v = a(c, CO2, 0)
            put(c, None if v is None else round(v))
        elif c == "smoke":
            v = a(c, SMOKE, 1)
            put(c, None if v is None else v != 0)
        elif c == "battery":
            v = attrs.get(f"{where[c]['ep']}/47/12")
            put(c, None if v is None else round(v / 2))
        elif c == "power_w":
            v = a(c, EPOWER, 8)
            put(c, None if v is None else round(v / 1000, 1))
        elif c == "energy_kwh":
            v = a(c, EENERGY, 1)
            if isinstance(v, dict):
                put(c, round(v.get("0", v.get("energy", 0)) / 1_000_000, 2))
    return s


def hex_to_xy(h: str) -> tuple[int, int]:
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(int(h[i:i + 2], 16)) for i in (1, 3, 5))
    X = r * 0.4124 + g * 0.3576 + b * 0.1805
    Y = r * 0.2126 + g * 0.7152 + b * 0.0722
    Z = r * 0.0193 + g * 0.1192 + b * 0.9505
    t = X + Y + Z or 1
    return round(X / t * 65535), round(Y / t * 65535)


def commands_for(where: dict, attrs: dict, node_id: int, changes: dict) -> list[tuple[str, dict]]:
    """CLOAK changes -> Matter server commands (command name, arguments)."""
    out: list[tuple[str, dict]] = []
    no_opts = {"transitionTime": 0, "optionsMask": 0, "optionsOverride": 0}

    def cmd(c, cluster, name, payload=None, timed=None):
        args = {"node_id": node_id, "endpoint_id": where[c]["ep"], "cluster_id": cluster,
                "command_name": name, "payload": payload or {}}
        if timed:
            args["timed_request_timeout_ms"] = timed
        out.append(("device_command", args))

    def write(c, cluster, attr, value):
        out.append(("write_attribute", {"node_id": node_id, "attribute_path": f"{where[c]['ep']}/{cluster}/{attr}",
                                        "value": value}))

    for c, v in changes.items():
        if c not in where:
            raise AdapterError(f"This device doesn't support {c}")
        if c == "power":
            cmd(c, ONOFF, "On" if v else "Off")
        elif c == "brightness":
            cmd(c, LEVEL, "MoveToLevelWithOnOff", {"level": max(1, round(v / 100 * 254)) if v else 0, **no_opts})
        elif c == "color_temp":
            cmd(c, COLOR, "MoveToColorTemperature", {"colorTemperatureMireds": kelvin_to_mired(v), **no_opts})
        elif c == "color":
            if where[c].get("hs"):
                hue, sat = hex_to_hs(v)
                cmd(c, COLOR, "MoveToHueAndSaturation",
                    {"hue": round(hue / 360 * 254), "saturation": round(sat / 100 * 254), **no_opts})
            else:
                x, y = hex_to_xy(v)
                cmd(c, COLOR, "MoveToColor", {"colorX": x, "colorY": y, **no_opts})
        elif c == "lock":
            cmd(c, LOCK, "LockDoor" if v == "locked" else "UnlockDoor", {}, timed=10000)
        elif c == "target_temp":
            mode = attrs.get(f"{where[c]['ep']}/{THERMO}/28")
            write(c, THERMO, 17 if mode == 3 else 18, round(v * 100))
        elif c == "mode":
            write(c, THERMO, 28, {v2: k for k, v2 in MODE_TO.items()}[v])
        elif c == "position":
            cmd(c, COVER, "GoToLiftPercentage", {"liftPercent100thsValue": round((100 - v) * 100)})
        elif c == "cover":
            cmd(c, COVER, {"open": "UpOrOpen", "close": "DownOrClose", "stop": "StopMotion"}[v])
        elif c == "fan_speed":
            write(c, FAN, 2, int(v))
        else:
            raise AdapterError(f"{c} can't be changed")
    return out


class MatterAdapter(Adapter):
    protocol = "matter"
    label = "Matter"
    pair_kind = "code"
    service_hint = "The Matter service isn't running. Restarting CLOAK usually fixes this."

    def __init__(self, hub, url: str | None = None, connect=default_connect):
        super().__init__(hub)
        self.url = url or os.environ.get("CLOAK_MATTER_URL", "ws://127.0.0.1:5580/ws")
        self.connect = connect
        self.rpc: WsRpc | None = None
        self.nodes: dict[int, dict] = {}            # node id -> node dict (attributes kept current)
        self.devices: dict[str, dict] = {}          # native id -> {"node": id, "where": ...}
        self.info: dict = {}

    async def run(self) -> None:
        ws = await self.connect(self.url)
        try:
            self.rpc = WsRpc(ws, "message_id", self.on_event,
                             is_result=lambda m: "message_id" in m and ("result" in m or "error_code" in m),
                             result_of=_result)
            self.info = await self.rpc.recv_json()
            if "fabric_id" not in self.info:
                raise ConnectionError("this isn't a Matter server")
            pump = asyncio.create_task(self.rpc.pump())
            try:
                nodes = await self.rpc.call("start_listening")
                self.load_nodes(nodes)
                self.state, self.detail = "connected", ""
                await pump
            finally:
                pump.cancel()
        finally:
            self.rpc = None
            await ws.close()

    def status(self) -> dict:
        s = super().status()
        s["thread_ready"] = bool(self.info.get("thread_credentials_set"))
        s["wifi_ready"] = bool(self.info.get("wifi_credentials_set"))
        return s

    def load_nodes(self, nodes: list[dict]) -> None:
        current: set[str] = set()
        for n in nodes:
            current |= self._node(n)
        self.hub.sync_protocol(self.protocol, current)

    def _node(self, node: dict) -> set[str]:
        nid = node["node_id"]
        self.nodes[nid] = node
        attrs = node.get("attributes") or {}
        eps = sorted(e for e in _eps(attrs) if e != 0)
        groups: list[tuple[str, list[int]]]
        if node.get("is_bridge"):
            groups = [(f"{nid}-{e}", [e]) for e in eps if f"{e}/{BRIDGED}/5" in attrs or f"{e}/{BRIDGED}/3" in attrs]
        else:
            groups = [(str(nid), eps)]
        ids = set()
        for native, group in groups:
            caps, where = map_endpoints(attrs, group)
            if not caps:
                continue
            self.devices[native] = {"node": nid, "where": where}
            ep = group[0]
            label = (attrs.get(f"{ep}/{BRIDGED}/5") or attrs.get("0/40/5") or attrs.get(f"{ep}/{BRIDGED}/3")
                     or attrs.get("0/40/3") or f"Matter device {native}")
            self.hub.upsert(DeviceInfo(
                self.protocol, native, label, caps,
                manufacturer=attrs.get(f"{ep}/{BRIDGED}/1") or attrs.get("0/40/1") or "",
                model=attrs.get(f"{ep}/{BRIDGED}/3") or attrs.get("0/40/3") or "",
                kind=kind_for(caps), state=read_state(attrs, where), available=node.get("available", True)))
            ids.add(native)
        return ids

    def on_event(self, msg: dict) -> None:
        ev, data = msg.get("event"), msg.get("data")
        if ev == "attribute_updated" and isinstance(data, list) and len(data) == 3:
            nid, path, value = data
            node = self.nodes.get(nid)
            if node is None:
                return
            node.setdefault("attributes", {})[path] = value
            ep = int(path.split("/")[0])
            for native, d in self.devices.items():
                if d["node"] == nid and (ep == 0 or any(w["ep"] == ep for w in d["where"].values())):
                    self.hub.update_state(f"{self.protocol}:{native}", read_state(node["attributes"], d["where"]))
        elif ev in ("node_added", "node_updated") and isinstance(data, dict):
            if ev == "node_added":
                self.hub.pairing_progress(self.protocol, "Device added.", done=True)
            self._node(data)
        elif ev == "node_removed":
            for native in [k for k, d in self.devices.items() if d["node"] == data]:
                self.devices.pop(native)
                self.hub.forget(self.protocol, native)
        elif ev == "node_event" and isinstance(data, dict) and data.get("cluster_id") == 59:
            nid, ep = data.get("node_id"), data.get("endpoint_id")
            native = f"{nid}-{ep}" if f"{nid}-{ep}" in self.devices else str(nid)
            self.hub.update_state(f"{self.protocol}:{native}", {"button": f"{ep}:{data.get('event_id')}"})

    async def set(self, native_id: str, changes: dict) -> None:
        self.require_connected()
        d = self.devices.get(native_id)
        if d is None or self.rpc is None:
            raise AdapterError("The Matter server doesn't know this device any more")
        attrs = self.nodes[d["node"]].get("attributes", {})
        for name, args in commands_for(d["where"], attrs, d["node"], changes):
            try:
                await self.rpc.call(name, **args)
            except RpcError as e:
                raise AdapterError(f"The device didn't accept that: {e}") from e

    async def pair(self, params: dict) -> dict:
        self.require_connected()
        assert self.rpc
        if params.get("thread_dataset"):
            await self.rpc.call("set_thread_dataset", dataset=str(params["thread_dataset"]).strip())
            self.info["thread_credentials_set"] = True
            return {"status": "saved", "detail": "Thread network saved."}
        if params.get("wifi_ssid"):
            await self.rpc.call("set_wifi_credentials", ssid=params["wifi_ssid"], credentials=params.get("wifi_password", ""))
            self.info["wifi_credentials_set"] = True
            return {"status": "saved", "detail": "Wi-Fi details saved for new Matter devices."}
        code = str(params.get("code", "")).strip().replace("-", "").replace(" ", "")
        if not (code.startswith("MT:") or (code.isdigit() and len(code) in (11, 21))):
            raise AdapterError("That doesn't look like a Matter code. Use the 11-digit number under the QR code, "
                               "or the text from scanning it (it starts with MT:).")
        self.hub.pairing_progress(self.protocol, "Adding the device; this can take a minute…")
        try:
            node = await self.rpc.call("commission_with_code", code=code, network_only=bool(params.get("network_only")),
                                       timeout=180)
        except RpcError as e:
            raise AdapterError(f"Couldn't add it: {e}. If it's already set up with another app, use that app's "
                               "'Share with other services' / 'Turn on pairing mode' option to get a new code.") from e
        except asyncio.TimeoutError:
            raise AdapterError("The device didn't respond. Keep it close to CLOAK and try again.") from None
        ids = self._node(node) if isinstance(node, dict) else set()
        return {"status": "added", "devices": sorted(f"{self.protocol}:{i}" for i in ids)}

    async def remove(self, native_id: str) -> None:
        d = self.devices.get(native_id)
        if self.rpc and d and self.state == "connected" and "-" not in native_id:
            try:
                await self.rpc.call("remove_node", node_id=d["node"])
            except RpcError:
                pass


def _result(msg: dict) -> Any:
    if "error_code" in msg:
        raise RpcError(msg.get("details") or f"error {msg['error_code']}")
    return msg.get("result")

