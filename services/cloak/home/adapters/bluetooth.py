"""Bluetooth through BlueZ (the Linux Bluetooth stack).

Two kinds of Bluetooth devices:

* Peripherals: headphones, speakers, keyboards, game controllers. Found with a
  search, paired (home/bluez.py), then connected/disconnected from CLOAK.
  Audio devices become sound outputs automatically through PipeWire.
* BLE sensors that broadcast readings using the open BTHome v2 format (Shelly
  BLU, many ESPHome and ATC-firmware thermometers…). They're heard passively
  with bleak; nothing needs pairing.

Vendor-specific BLE gadgets with their own private protocols (many bulbs and
plugs sold with a phone app) can't be recognised generically; Matter versions
of those products can.
"""
from __future__ import annotations

import asyncio
import logging
import re
from contextlib import asynccontextmanager
from typing import Any

from ..bluez import BlueZ, BlueZError, tidy
from ..model import DeviceInfo, cap
from .base import Adapter, AdapterError

log = logging.getLogger("cloak.bluetooth")

BTHOME_UUID = "0000fcd2-0000-1000-8000-00805f9b34fb"
MAC_RE = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")

# BTHome v2 object id -> (size, CLOAK capability, factor, signed)
BTHOME = {
    0x00: (1, None, 1, False),            # packet id
    0x01: (1, "battery", 1, False),
    0x02: (2, "temperature", 0.01, True),
    0x03: (2, "humidity", 0.01, False),
    0x04: (3, None, 0.01, False),         # pressure
    0x05: (3, "illuminance", 0.01, False),
    0x0A: (3, "energy_kwh", 0.001, False),
    0x0B: (3, "power_w", 0.01, False),
    0x0C: (2, None, 0.001, False),        # voltage
    0x0F: (1, None, 1, False),            # generic boolean
    0x10: (1, "power", 1, False),
    0x11: (1, "contact", 1, False),       # opening
    0x12: (2, "co2", 1, False),
    0x14: (2, None, 0.01, False),         # moisture
    0x1A: (1, "contact", 1, False),       # door
    0x20: (1, "leak", 1, False),          # moisture (wet)
    0x21: (1, "motion", 1, False),
    0x29: (1, "smoke", 1, False),
    0x2D: (1, "contact", 1, False),       # window
    0x2E: (1, "humidity", 1, False),
    0x2F: (1, None, 1, False),            # moisture %
    0x3A: (1, "button", 1, False),
    0x3F: (2, None, 0.1, True),           # rotation
    0x45: (2, "temperature", 0.1, True),
}
BUTTON_EVENTS = {1: "press", 2: "double_press", 3: "triple_press", 4: "long_press", 5: "long_double_press",
                 6: "long_triple_press", 0x80: "hold_press"}


def parse_bthome(data: bytes) -> dict[str, Any] | None:
    """Decode an unencrypted BTHome v2 service-data payload. Returns None if it isn't one."""
    if not data:
        return None
    info = data[0]
    if info & 0x01 or (info >> 5) != 2:
        return None              # encrypted (needs a per-device key) or not version 2
    out: dict[str, Any] = {}
    i = 1
    while i < len(data):
        oid = data[i]
        spec = BTHOME.get(oid)
        if spec is None:
            break                # unknown object: sizes after it can't be known
        size, name, factor, signed = spec
        raw = data[i + 1:i + 1 + size]
        if len(raw) < size:
            break
        val = int.from_bytes(raw, "little", signed=signed)
        i += 1 + size
        if name is None:
            continue
        if name == "button":
            if val:
                out["button"] = BUTTON_EVENTS.get(val, "press")
        elif name in ("contact", "motion", "leak", "smoke", "power"):
            out[name] = bool(val)
        else:
            v = val * factor
            out[name] = round(v, 2) if factor != 1 else int(v)
    return out


def info_of(d: dict) -> DeviceInfo:
    caps, state = {"connected": cap("connected")}, {"connected": d["connected"]}
    if d["battery"] is not None:
        caps["battery"], state["battery"] = cap("battery"), int(d["battery"])
    return DeviceInfo(BluetoothAdapter.protocol, d["address"], d["name"] or f"Bluetooth device {d['address'][-5:]}", caps,
                      kind="speaker" if d["sound"] else "other", state=state, model=d["kind"].capitalize() if d["kind"] != "other" else "")


class BluetoothAdapter(Adapter):
    protocol = "bluetooth"
    label = "Bluetooth"
    pair_kind = "scan"
    refresh_seconds = 30

    def __init__(self, hub, bluez: BlueZ | None = None, scanner_factory=None):
        super().__init__(hub)
        self.bluez = bluez or BlueZ()
        self.bluez.say = self._say
        self.scanner_factory = scanner_factory
        self.scanner = None
        self.searching = False
        self.message, self.why = "", ""          # the last thing that happened, for Settings > Bluetooth
        self.nearby: list[dict] = []
        self.unnamed = 0
        self.paired: list[dict] = []

    def _say(self, text: str) -> None:
        self.message, self.why = text, ""
        self.hub.pairing_progress(self.protocol, text)

    async def run(self) -> None:
        try:
            await self.bluez.power(True)
        except BlueZError as e:
            raise ConnectionError(str(e)) from e
        self.state, self.detail = "connected", ""
        await self._start_ble()
        try:
            while True:
                await self.refresh()
                await asyncio.sleep(self.refresh_seconds)
        finally:
            await self._stop_ble()

    async def _start_ble(self) -> None:
        try:
            factory = self.scanner_factory
            if factory is None:
                from bleak import BleakScanner
                factory = lambda cb: BleakScanner(detection_callback=cb, scanning_mode="active")  # noqa: E731
            self.scanner = factory(self.on_advertisement)
            await self.scanner.start()
        except Exception as e:  # noqa: BLE001 - BLE sensors are optional; peripherals still work
            self.scanner = None
            self.detail = f"BLE sensor listening unavailable: {e}"

    async def _stop_ble(self) -> None:
        scanner, self.scanner = self.scanner, None
        if scanner is not None:
            try:
                await scanner.stop()
            except Exception as e:  # noqa: BLE001
                log.info("stopping the sensor scan: %s", e)

    @asynccontextmanager
    async def quiet(self):
        """Listening for sensors all the time gets in the way of finding and pairing things: pause it."""
        was = self.scanner is not None
        await self._stop_ble()
        try:
            yield
        finally:
            if was:
                await self._start_ble()

    def on_advertisement(self, device, adv) -> None:
        data = (getattr(adv, "service_data", None) or {}).get(BTHOME_UUID)
        if not data:
            return
        reading = parse_bthome(bytes(data))
        if not reading:
            return
        mac = device.address.upper()
        did = f"{self.protocol}:{mac}"
        if self.hub.has(did):
            self.hub.update_state(did, reading)
            self.hub.set_available(did, True)
        else:
            caps = {k: cap(k, writable=False) for k in reading}
            name = getattr(adv, "local_name", None) or getattr(device, "name", None) or f"BLE sensor {mac[-5:]}"
            self.hub.discover(DeviceInfo(self.protocol, mac, name, caps, manufacturer="BTHome", kind="sensor",
                                         state=reading), note="Bluetooth sensor nearby. Add it if it's yours.")

    async def refresh(self) -> None:
        try:
            self.paired = [d for d in await self.bluez.devices() if d["paired"]]
        except BlueZError as e:
            log.info("Bluetooth: %s (%s)", e, e.detail)
            raise ConnectionError(str(e)) from e
        for d in self.paired:
            self.hub.upsert(info_of(d))
        # BTHome sensors are heard, not paired, so they're never in the paired list.
        self.hub.sync_protocol(self.protocol, {d["address"] for d in self.paired},
                               keep=lambda d: d.get("manufacturer") == "BTHome")

    def _heard(self, devices: list[dict]) -> None:
        self.nearby, self.unnamed = tidy(devices)

    async def scan(self, seconds: float = 16) -> list[dict]:
        self.require_connected()
        if self.searching:
            raise AdapterError("Already searching")
        self.searching, self.nearby, self.unnamed, self.message, self.why = True, [], 0, "", ""
        try:
            async with self.quiet():
                self._heard(await self.bluez.search(seconds, self._heard))
        except BlueZError as e:
            self.message, self.why = str(e), e.detail
            raise AdapterError(str(e)) from e
        finally:
            self.searching = False
        return self.nearby

    async def pair(self, params: dict) -> dict:
        self.require_connected()
        if params.get("scan"):
            return {"status": "found", "nearby": await self.scan(max(2, min(30, float(params.get("seconds", 16)))))}
        mac = str(params.get("address", "")).upper()
        if not MAC_RE.match(mac):
            raise AdapterError("Pick a device from the scan first")
        try:
            async with self.quiet():
                d = await self.bluez.pair(mac)
        except BlueZError as e:
            await self.refresh()
            self.message, self.why = str(e), e.detail
            log.warning("pairing %s: %s", mac, e.detail)
            raise AdapterError(f"{e}." + (f" ({e.detail})" if e.detail else "")) from e
        await self.refresh()
        self.nearby = [x for x in self.nearby if x["name"] != d["name"]]
        self.message, self.why = f"{d['name'] or 'The device'} is paired and connected", ""
        return {"status": "added", "devices": [f"{self.protocol}:{d['address']}"], "name": d["name"], "sound": d["sound"], "address": d["address"]}

    async def set(self, native_id: str, changes: dict) -> None:
        self.require_connected()
        if "connected" not in changes:
            raise AdapterError("Bluetooth sensors only report readings")
        try:
            await (self.bluez.connect if changes["connected"] else self.bluez.disconnect)(native_id)
        except BlueZError as e:
            self.message, self.why = str(e), e.detail
            raise AdapterError(f"{e}." + (f" ({e.detail})" if e.detail else "")) from e
        self.hub.update_state(f"{self.protocol}:{native_id}", {"connected": bool(changes["connected"])})

    async def remove(self, native_id: str) -> None:
        if MAC_RE.match(native_id) and self.state == "connected":
            try:
                await self.bluez.forget(native_id)
            except BlueZError as e:
                log.info("forgetting %s: %s", native_id, e.detail)
