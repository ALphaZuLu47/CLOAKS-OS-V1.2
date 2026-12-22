"""Wi-Fi and Ethernet devices found on the home network (mDNS / Bonjour).

Controlled directly over their open local APIs:
  * Shelly Gen2+ relays, plugs, dimmers and shutters (JSON-RPC over HTTP)
  * WLED LED controllers (JSON API)

Recognised and explained, but controlled another way:
  * Matter devices waiting to be set up (_matterc) -> add with their Matter code
  * HomeKit-only accessories (_hap) -> need Matter or a bridge
  * Philips Hue bridges -> add through Matter (Hue app › Settings › Matter)
  * Chromecast / AirPlay speakers and TVs -> media outputs, not controls

Only private-network addresses are ever contacted.
"""
from __future__ import annotations

import asyncio
import ipaddress
from typing import Any

import httpx

from ..model import DeviceInfo, cap, kind_for
from .base import Adapter, AdapterError

SERVICE_TYPES = ["_shelly._tcp.local.", "_wled._tcp.local.", "_http._tcp.local.", "_matterc._udp.local.",
                 "_hap._tcp.local.", "_hue._tcp.local.", "_googlecast._tcp.local.", "_airplay._tcp.local."]

GUIDANCE = {
    "_matterc._udp.local.": ("Matter device ready to set up", "Add it with Matter: type or scan the code on the device."),
    "_hap._tcp.local.": ("HomeKit accessory", "This one only speaks Apple HomeKit. If the maker offers a Matter "
                         "update, install it and add it with Matter."),
    "_hue._tcp.local.": ("Philips Hue Bridge", "In the Hue app go to Settings › Matter, then add it here with "
                         "Matter. Every Hue light then appears in CLOAK."),
    "_googlecast._tcp.local.": ("Chromecast / Google speaker", "Cast to it from Spotify or YouTube."),
    "_airplay._tcp.local.": ("AirPlay speaker or TV", "Play to it from Apple Music."),
}


def private_host(host: str) -> str:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if host.endswith(".local"):
            return host
        raise AdapterError("Use the device's local IP address, like 192.168.1.40") from None
    if not ip.is_private or ip.is_loopback:
        raise AdapterError("Only devices on your home network can be added")
    return host


# --- Shelly Gen2+ -------------------------------------------------------------
def shelly_caps(status: dict) -> tuple[dict, dict]:
    caps, comp = {}, {}
    for key, val in status.items():
        kind, _, idx = key.partition(":")
        if idx not in ("0", ""):
            continue
        if kind == "switch":
            caps["power"] = cap("power"); comp["power"] = key
            if "apower" in val:
                caps["power_w"] = cap("power_w")
            if "aenergy" in val:
                caps["energy_kwh"] = cap("energy_kwh")
        elif kind == "light":
            caps["power"] = cap("power"); caps["brightness"] = cap("brightness"); comp["power"] = comp["brightness"] = key
        elif kind == "cover":
            caps["position"] = cap("position"); caps["cover"] = cap("cover"); comp["position"] = comp["cover"] = key
            if "apower" in val:
                caps["power_w"] = cap("power_w")
        elif kind == "temperature" and "tC" in val:
            caps["temperature"] = cap("temperature"); comp["temperature"] = key
        elif kind == "humidity" and "rh" in val:
            caps["humidity"] = cap("humidity"); comp["humidity"] = key
    return caps, comp


def shelly_state(status: dict, comp: dict) -> dict:
    s: dict[str, Any] = {}
    for c, key in comp.items():
        v = status.get(key) or {}
        if c == "power":
            s["power"] = bool(v.get("output"))
            if "apower" in v:
                s["power_w"] = v["apower"]
            if "aenergy" in v:
                s["energy_kwh"] = round(v["aenergy"].get("total", 0) / 1000, 2)
        elif c == "brightness":
            s["brightness"] = v.get("brightness")
        elif c == "position":
            if v.get("current_pos") is not None:
                s["position"] = v["current_pos"]
            if "apower" in v:
                s["power_w"] = v["apower"]
        elif c == "temperature":
            s["temperature"] = v.get("tC")
        elif c == "humidity":
            s["humidity"] = v.get("rh")
    return {k: v for k, v in s.items() if v is not None}


def shelly_calls(comp: dict, changes: dict) -> list[tuple[str, dict]]:
    calls = []
    for c, v in changes.items():
        key = comp.get(c)
        if key is None:
            raise AdapterError(f"This device doesn't support {c}")
        kind, _, idx = key.partition(":")
        idn = int(idx or 0)
        if c == "power":
            calls.append(("Switch.Set" if kind == "switch" else "Light.Set", {"id": idn, "on": bool(v)}))
        elif c == "brightness":
            calls.append(("Light.Set", {"id": idn, "brightness": int(v), "on": v > 0}))
        elif c == "position":
            calls.append(("Cover.GoToPosition", {"id": idn, "pos": int(v)}))
        elif c == "cover":
            calls.append(({"open": "Cover.Open", "close": "Cover.Close", "stop": "Cover.Stop"}[v], {"id": idn}))
    return calls


# --- WLED ---------------------------------------------------------------------
def wled_state(state: dict) -> dict:
    s = {"power": bool(state.get("on")), "brightness": round(state.get("bri", 0) / 255 * 100)}
    try:
        r, g, b = state["seg"][0]["col"][0][:3]
        s["color"] = "#%02x%02x%02x" % (r, g, b)
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    return s


def wled_body(changes: dict) -> dict:
    body: dict[str, Any] = {}
    for c, v in changes.items():
        if c == "power":
            body["on"] = bool(v)
        elif c == "brightness":
            body["bri"] = round(v / 100 * 255)
            body["on"] = v > 0
        elif c == "color":
            body["seg"] = [{"col": [[int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16)]]}]
        else:
            raise AdapterError(f"This device doesn't support {c}")
    return body


class LanAdapter(Adapter):
    protocol = "wifi"
    label = "Wi-Fi devices"
    pair_kind = "auto"
    poll_seconds = 10

    def __init__(self, hub, http: httpx.AsyncClient, browser_factory=None):
        super().__init__(hub)
        self.http = http
        self.browser_factory = browser_factory
        self.devices: dict[str, dict] = {}     # native id -> {"host", "type": shelly|wled, "comp"}

    async def run(self) -> None:
        browser = None
        try:
            browser = await self._browse()
        except Exception as e:  # noqa: BLE001 - manual add by IP still works without mDNS
            self.detail = f"automatic discovery unavailable: {e}"
        self.state = "connected"
        try:
            while True:
                await self.poll()
                await asyncio.sleep(self.poll_seconds)
        finally:
            if browser is not None:
                await browser.close()

    async def _browse(self):
        if self.browser_factory:
            return await self.browser_factory(self.on_service)
        from zeroconf import ServiceStateChange
        from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo, AsyncZeroconf

        azc = AsyncZeroconf()
        loop = asyncio.get_running_loop()

        def changed(zeroconf, service_type, name, state_change):
            if state_change is not ServiceStateChange.Added:
                return

            async def resolve():
                info = AsyncServiceInfo(service_type, name)
                if await info.async_request(zeroconf, 3000):
                    addrs = info.parsed_addresses()
                    props = {k.decode(): (v or b"").decode(errors="replace") for k, v in (info.properties or {}).items()}
                    if addrs:
                        await self.on_service(service_type, name, addrs[0], props)
            loop.create_task(resolve())

        AsyncServiceBrowser(azc.zeroconf, SERVICE_TYPES, handlers=[changed])

        class Closer:
            async def close(self_inner):
                await azc.async_close()
        return Closer()

    async def on_service(self, service_type: str, name: str, host: str, props: dict) -> None:
        short = name.split(".")[0]
        if service_type in ("_shelly._tcp.local.", "_wled._tcp.local.") or \
                (service_type == "_http._tcp.local." and short.lower().startswith(("shelly", "wled"))):
            try:
                info = await self.probe(host)
            except AdapterError:
                return
            if not self.hub.has(info.id):
                self.hub.discover(info, note="Found on your Wi-Fi.")
            return
        if service_type in GUIDANCE:
            title, how = GUIDANCE[service_type]
            label = props.get("md") or props.get("fn") or short
            self.hub.discover(DeviceInfo(self.protocol, f"mdns-{short}", label, {}, model=title, kind="other"),
                              note=how, addable=False)

    async def probe(self, host: str) -> DeviceInfo:
        host = private_host(host)
        try:
            r = await self.http.get(f"http://{host}/rpc/Shelly.GetDeviceInfo", timeout=4)
            if r.status_code == 200 and "id" in r.json():
                di = r.json()
                status = (await self.http.get(f"http://{host}/rpc/Shelly.GetStatus", timeout=4)).json()
                caps, comp = shelly_caps(status)
                if not caps:
                    raise AdapterError("This Shelly has nothing CLOAK can control yet")
                nid = f"shelly-{di['id']}"
                self.devices[nid] = {"host": host, "type": "shelly", "comp": comp}
                return DeviceInfo(self.protocol, nid, di.get("name") or di.get("app") or di["id"], caps,
                                  manufacturer="Shelly", model=di.get("model", ""), kind=kind_for(caps),
                                  state=shelly_state(status, comp))
        except (httpx.HTTPError, ValueError):
            pass
        try:
            r = await self.http.get(f"http://{host}/json", timeout=4)
            if r.status_code == 200 and "state" in r.json() and "info" in r.json():
                j = r.json()
                info = j["info"]
                nid = f"wled-{info.get('mac', host)}"
                caps = {"power": cap("power"), "brightness": cap("brightness"), "color": cap("color")}
                self.devices[nid] = {"host": host, "type": "wled"}
                return DeviceInfo(self.protocol, nid, info.get("name", "WLED"), caps, manufacturer="WLED",
                                  model=f"{info.get('leds', {}).get('count', '?')} LEDs", kind="light",
                                  state=wled_state(j["state"]))
        except (httpx.HTTPError, ValueError):
            pass
        raise AdapterError("No supported device answered at that address (Shelly Gen2+ and WLED are supported).")

    def remember(self, native_id: str, meta: dict) -> None:
        """Restore a device's address after a restart (from the hub's saved record)."""
        if meta.get("host"):
            self.devices.setdefault(native_id, meta)

    async def poll(self) -> None:
        for nid, d in list(self.devices.items()):
            did = f"{self.protocol}:{nid}"
            if not self.hub.has(did):
                continue
            try:
                if d["type"] == "shelly":
                    st = (await self.http.get(f"http://{d['host']}/rpc/Shelly.GetStatus", timeout=4)).json()
                    if not d.get("comp"):
                        d["comp"] = shelly_caps(st)[1]
                    self.hub.update_state(did, shelly_state(st, d["comp"]))
                else:
                    self.hub.update_state(did, wled_state((await self.http.get(f"http://{d['host']}/json/state", timeout=4)).json()))
                self.hub.set_available(did, True)
            except (httpx.HTTPError, ValueError):
                self.hub.set_available(did, False)

    async def set(self, native_id: str, changes: dict) -> None:
        d = self.devices.get(native_id)
        if d is None:
            raise AdapterError("CLOAK lost this device's address; add it again")
        try:
            if d["type"] == "shelly":
                for i, (method, params) in enumerate(shelly_calls(d["comp"], changes)):
                    r = await self.http.post(f"http://{d['host']}/rpc", json={"id": i + 1, "method": method, "params": params}, timeout=5)
                    if r.status_code != 200 or "error" in r.json():
                        raise AdapterError(f"The Shelly refused that: {r.json().get('error', {}).get('message', r.status_code)}")
            else:
                r = await self.http.post(f"http://{d['host']}/json/state", json=wled_body(changes), timeout=5)
                if r.status_code != 200:
                    raise AdapterError(f"WLED answered {r.status_code}")
        except httpx.HTTPError as e:
            raise AdapterError("The device didn't answer. Is it powered and on Wi-Fi?") from e
        self.hub.update_state(f"{self.protocol}:{native_id}", changes)

    async def pair(self, params: dict) -> dict:
        info = await self.probe(str(params.get("host", "")).strip())
        self.hub.upsert(info)
        return {"status": "added", "devices": [info.id]}

    def record_meta(self, native_id: str) -> dict:
        return self.devices.get(native_id, {})
