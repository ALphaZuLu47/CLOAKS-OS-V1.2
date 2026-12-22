"""Z-Wave through Z-Wave JS Server (ws://127.0.0.1:3000).

Z-Wave devices describe themselves as Command Classes (Binary Switch,
Multilevel Sensor, Door Lock…). Z-Wave JS interviews each device and lists
every value with metadata; this adapter maps the standard Command Classes onto
CLOAK capabilities.

Secure inclusion (S2) asks the user for the first five digits of the device's
DSK, printed on the device or its box; the hub surfaces that as a pairing step.
"""
from __future__ import annotations

import asyncio
import os
from typing import Any

from ..model import DeviceInfo, cap, kind_for
from ..wsrpc import RpcError, WsRpc, default_connect
from .base import Adapter, AdapterError

SCHEMA = 35
COVER_WORDS = ("window", "blind", "shade", "curtain", "motor", "garage")


def _f_to_c(v: float, unit: str | None) -> float:
    return round((v - 32) * 5 / 9, 1) if unit and "F" in unit else v


def _vid(v: dict) -> dict:
    out = {"commandClass": v["commandClass"], "endpoint": v.get("endpoint", 0), "property": v["property"]}
    if v.get("propertyKey") is not None:
        out["propertyKey"] = v["propertyKey"]
    return out


def _key(v: dict) -> str:
    return f"{v.get('endpoint', 0)}-{v['commandClass']}-{v['property']}-{v.get('propertyKey')}"


def map_node(node: dict) -> tuple[dict, dict, dict]:
    """Node state -> (caps, writes: cap -> value id + conversion, reads: value key -> (cap, conversion))."""
    caps: dict[str, dict] = {}
    writes: dict[str, dict] = {}
    reads: dict[str, tuple[str, str, Any]] = {}
    dc = node.get("deviceClass") or {}
    label = " ".join(str((dc.get(k) or {}).get("label", "")) for k in ("generic", "specific")).lower()
    is_cover = any(w in label for w in COVER_WORDS)
    eps = sorted({v.get("endpoint", 0) for v in node.get("values", [])})
    main_ep = 1 if 1 in eps and any(v.get("endpoint") == 1 and v["commandClass"] in (37, 38) for v in node.get("values", [])) else 0

    for v in node.get("values", []):
        cc, prop, pk, ep = v["commandClass"], v["property"], v.get("propertyKey"), v.get("endpoint", 0)
        meta = v.get("metadata") or {}
        k = _key(v)
        if cc in (37, 38, 51) and ep not in (0, main_ep):
            continue
        if cc == 37 and prop == "targetValue":
            caps["power"] = cap("power"); writes["power"] = {"id": _vid(v), "conv": "bool"}
        elif cc == 37 and prop == "currentValue":
            reads[k] = ("power", "bool", None)
        elif cc == 38 and prop == "targetValue":
            c = "position" if is_cover else "brightness"
            caps[c] = cap(c); writes[c] = {"id": _vid(v), "conv": "pct99"}
            if not is_cover:
                caps["power"] = cap("power"); writes["power"] = {"id": _vid(v), "conv": "onoff99"}
        elif cc == 38 and prop == "currentValue":
            reads[k] = ("position" if is_cover else "brightness", "pct99", None)
        elif cc == 51 and prop == "targetColor":
            caps["color"] = cap("color"); writes["color"] = {"id": _vid(v), "conv": "rgb"}
        elif cc == 51 and prop == "currentColor" and pk is None:
            reads[k] = ("color", "rgb", None)
        elif cc == 49:
            name = str(prop).lower()
            unit = meta.get("unit")
            c = ("temperature" if "temperature" in name else "humidity" if "humidity" in name
                 else "illuminance" if "illuminance" in name else "co2" if "carbon dioxide" in name else None)
            if c:
                caps[c] = cap(c); reads[k] = (c, "temp" if c == "temperature" else "num", unit)
        elif cc == 48:
            name = str(prop).lower()
            c = {"motion": "motion", "door/window": "contact", "water": "leak", "smoke": "smoke"}.get(name)
            if c:
                caps[c] = cap(c); reads[k] = (c, "bool", None)
        elif cc == 113:
            name, key = str(prop).lower(), str(pk or "").lower()
            if name == "home security" and "motion" in key:
                caps["motion"] = cap("motion"); reads[k] = ("motion", "notif", (8,))
            elif name == "access control" and "door state" in key:
                caps["contact"] = cap("contact"); reads[k] = ("contact", "notif", (22, 0x1600))
            elif name == "water alarm":
                caps["leak"] = cap("leak"); reads[k] = ("leak", "notif", (1, 2))
            elif name == "smoke alarm":
                caps["smoke"] = cap("smoke"); reads[k] = ("smoke", "notif", (1, 2))
        elif cc == 98 and prop == "targetMode":
            caps["lock"] = cap("lock"); writes["lock"] = {"id": _vid(v), "conv": "lock"}
        elif cc == 98 and prop == "currentMode":
            reads[k] = ("lock", "lock", None)
        elif cc == 64 and prop == "mode":
            states = (meta.get("states") or {})
            opts = [n for code, n in (("0", "off"), ("1", "heat"), ("2", "cool"), ("3", "auto")) if code in states] or ["off", "heat"]
            caps["mode"] = cap("mode", options=opts); writes["mode"] = {"id": _vid(v), "conv": "mode"}
            reads[k] = ("mode", "mode", None)
        elif cc == 67 and prop == "setpoint" and pk in (1, None) and "target_temp" not in writes:
            unit = meta.get("unit")
            caps["target_temp"] = cap("target_temp"); writes["target_temp"] = {"id": _vid(v), "conv": "temp", "unit": unit}
            reads[k] = ("target_temp", "temp", unit)
        elif cc == 128 and prop == "level":
            caps["battery"] = cap("battery"); reads[k] = ("battery", "num", None)
        elif cc == 50 and prop == "value" and pk in (66049, 65537):
            c = "power_w" if pk == 66049 else "energy_kwh"
            caps[c] = cap(c); reads[k] = (c, "num", None)
        elif cc == 91 and prop == "scene":
            caps["button"] = cap("button"); reads[k] = ("button", "scene", pk)
    return caps, writes, reads


MODES = {0: "off", 1: "heat", 2: "cool", 3: "auto"}


def convert_read(conv: str, extra: Any, value: Any) -> Any:
    if value is None:
        return None
    if conv == "bool":
        return bool(value)
    if conv == "pct99":
        return round(min(value, 99) / 99 * 100)
    if conv == "rgb" and isinstance(value, dict):
        return "#%02x%02x%02x" % (value.get("red", 0), value.get("green", 0), value.get("blue", 0))
    if conv == "temp":
        return _f_to_c(float(value), extra)
    if conv == "notif":
        return value in extra
    if conv == "lock":
        return "locked" if value == 255 else "unlocked"
    if conv == "mode":
        return MODES.get(value, "auto")
    if conv == "scene":
        return f"{extra}:{value}"
    return value


def convert_write(w: dict, value: Any) -> Any:
    conv = w["conv"]
    if conv == "bool":
        return bool(value)
    if conv == "pct99":
        return round(value / 100 * 99)
    if conv == "onoff99":
        return 255 if value else 0          # 255 = "restore previous level"
    if conv == "rgb":
        return {"red": int(value[1:3], 16), "green": int(value[3:5], 16), "blue": int(value[5:7], 16)}
    if conv == "lock":
        return 255 if value == "locked" else 0
    if conv == "mode":
        return {v: k for k, v in MODES.items()}[value]
    if conv == "temp":
        return round(value * 9 / 5 + 32) if w.get("unit") and "F" in w["unit"] else value
    return value


class ZWaveAdapter(Adapter):
    protocol = "zwave"
    label = "Z-Wave"
    pair_kind = "permit"
    service_hint = "No Z-Wave stick found. Plug in a USB Z-Wave stick and CLOAK starts Z-Wave by itself."

    def __init__(self, hub, url: str | None = None, connect=default_connect):
        super().__init__(hub)
        self.url = url or os.environ.get("CLOAK_ZWAVE_URL", "ws://127.0.0.1:3000")
        self.connect = connect
        self.rpc: WsRpc | None = None
        self.nodes: dict[str, dict] = {}       # node id -> {"writes", "reads"}

    async def run(self) -> None:
        ws = await self.connect(self.url)
        try:
            self.rpc = WsRpc(ws, "messageId", self.on_event,
                             is_result=lambda m: m.get("type") == "result", result_of=_result)
            hello = await self.rpc.recv_json()
            if hello.get("type") != "version":
                raise ConnectionError("this isn't a Z-Wave JS server")
            pump = asyncio.create_task(self.rpc.pump())
            try:
                await self.rpc.call("set_api_schema", schemaVersion=min(SCHEMA, hello.get("maxSchemaVersion", SCHEMA)))
                state = await self.rpc.call("start_listening")
                self.load_state(state["state"])
                self.state, self.detail = "connected", ""
                await pump
            finally:
                pump.cancel()
        finally:
            self.rpc = None
            await ws.close()

    def load_state(self, state: dict) -> None:
        current = set()
        for node in state.get("nodes", []):
            if node.get("isControllerNode"):
                continue
            nid = self._node(node)
            if nid:
                current.add(nid)
        self.hub.sync_protocol(self.protocol, current)

    def _node(self, node: dict) -> str | None:
        caps, writes, reads = map_node(node)
        if not caps:
            return None                         # not interviewed yet; arrives later with "ready"
        nid = str(node["nodeId"])
        self.nodes[nid] = {"writes": writes, "reads": reads}
        cfg = node.get("deviceConfig") or {}
        name = node.get("name") or cfg.get("description") or node.get("productLabel") or f"Z-Wave device {nid}"
        state = {}
        for v in node.get("values", []):
            r = reads.get(_key(v))
            if r and r[1] != "scene":
                val = convert_read(r[1], r[2], v.get("value"))
                if val is not None:
                    state[r[0]] = val
        if "brightness" in state and "power" in caps and "power" not in state:
            state["power"] = state["brightness"] > 0
        self.hub.upsert(DeviceInfo(self.protocol, nid, name, caps, manufacturer=cfg.get("manufacturer", ""),
                                   model=cfg.get("label", ""), kind=kind_for(caps), state=state,
                                   available=node.get("status") != 3))
        return nid

    def on_event(self, msg: dict) -> None:
        if msg.get("type") != "event":
            return
        ev = msg.get("event") or {}
        name, src = ev.get("event"), ev.get("source")
        if src == "node":
            nid = str(ev.get("nodeId"))
            if name in ("value updated", "value notification"):
                a = ev.get("args") or {}
                node = self.nodes.get(nid)
                r = node and node["reads"].get(_key(a))
                if r:
                    val = convert_read(r[1], r[2], a.get("newValue", a.get("value")))
                    if val is not None:
                        ch = {r[0]: val}
                        if r[0] == "brightness" and "power" in node["writes"]:
                            ch["power"] = val > 0
                        self.hub.update_state(f"{self.protocol}:{nid}", ch)
            elif name == "ready" and ev.get("nodeState"):
                self._node(ev["nodeState"])
            elif name == "dead":
                self.hub.set_available(f"{self.protocol}:{nid}", False)
            elif name == "alive":
                self.hub.set_available(f"{self.protocol}:{nid}", True)
        elif src == "controller":
            if name == "node added":
                self.hub.pairing_progress(self.protocol, "Device joined, finding out what it can do…")
            elif name == "node removed":
                self.hub.forget(self.protocol, str((ev.get("node") or {}).get("nodeId")))
            elif name == "grant security classes":
                asyncio.ensure_future(self._grant((ev.get("requested") or {})))
            elif name == "validate dsk and enter pin":
                self.hub.pairing_progress(self.protocol, "Enter the first 5 digits of the code on the device",
                                          needs="pin", hint=ev.get("dsk", ""))
            elif name == "inclusion stopped":
                self.hub.pairing_progress(self.protocol, "Stopped listening for new devices.", done=True)

    async def _grant(self, requested: dict) -> None:
        if self.rpc:
            await self.rpc.call("controller.grant_security_classes", inclusionGrant={
                "securityClasses": requested.get("securityClasses", []),
                "clientSideAuth": bool(requested.get("clientSideAuth"))})

    async def set(self, native_id: str, changes: dict) -> None:
        self.require_connected()
        node = self.nodes.get(native_id)
        if node is None or self.rpc is None:
            raise AdapterError("Z-Wave JS doesn't know this device any more")
        for c, v in changes.items():
            w = node["writes"].get(c)
            if w is None:
                raise AdapterError(f"This device doesn't support {c}")
            try:
                await self.rpc.call("node.set_value", nodeId=int(native_id), valueId=w["id"], value=convert_write(w, v))
            except RpcError as e:
                raise AdapterError(f"The device didn't accept that: {e}") from e

    async def pair(self, params: dict) -> dict:
        self.require_connected()
        assert self.rpc
        if params.get("pin"):
            await self.rpc.call("controller.validate_dsk_and_enter_pin", pin=str(params["pin"]))
            return {"status": "verifying"}
        if params.get("stop"):
            await self.rpc.call("controller.stop_inclusion")
            return {"status": "stopped"}
        await self.rpc.call("controller.begin_inclusion", options={"strategy": 0})
        return {"status": "listening", "seconds": 60,
                "instructions": "Press the device's Z-Wave button now (often three quick presses). "
                                "Secure devices will ask for the 5-digit code printed on them."}

    async def remove(self, native_id: str) -> None:
        if self.rpc and self.state == "connected":
            try:
                await self.rpc.call("controller.remove_failed_node", nodeId=int(native_id))
            except RpcError:
                pass    # healthy nodes must be excluded with their button; the hub forgets them anyway


def _result(msg: dict) -> Any:
    if not msg.get("success"):
        raise RpcError(msg.get("message") or msg.get("errorCode") or "failed")
    return msg.get("result")
