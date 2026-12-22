"""Bluetooth through BlueZ (the Linux Bluetooth stack).

Two kinds of Bluetooth devices:

* Peripherals: headphones, speakers, keyboards, game controllers. Found with a
  scan, paired with bluetoothctl, then connected/disconnected from CLOAK.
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
import re
from typing import Any, Awaitable, Callable

from ..model import DeviceInfo, cap
from .base import Adapter, AdapterError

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


INFO_RE = re.compile(r"^\s*(\w[\w ]*):\s*(.*)$")


def parse_info(text: str) -> dict[str, str]:
    """`bluetoothctl info <mac>` -> {"Name": ..., "Paired": "yes", ...}"""
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = INFO_RE.match(line)
        if m and m.group(1) not in out:
            out[m.group(1)] = m.group(2).strip()
    return out


def parse_devices(text: str) -> list[tuple[str, str]]:
    out = []
    for line in text.splitlines():
        m = re.search(r"Device ([0-9A-F:]{17}) (.+)$", line.strip())
        if m:
            out.append((m.group(1), m.group(2)))
    return out


def kind_from_icon(icon: str) -> str:
    if icon.startswith("audio") or icon in ("multimedia-player",):
        return "speaker"
    return "other"


Runner = Callable[..., Awaitable[tuple[int, str]]]


async def run_bluetoothctl(*args: str, timeout: float = 30) -> tuple[int, str]:
    try:
        p = await asyncio.create_subprocess_exec("bluetoothctl", *args, stdout=asyncio.subprocess.PIPE,
                                                 stderr=asyncio.subprocess.STDOUT)
    except FileNotFoundError:
        return 127, "bluetoothctl isn't installed"
    try:
        out, _ = await asyncio.wait_for(p.communicate(), timeout)
    except asyncio.TimeoutError:
        p.kill()
        return 124, "timed out"
    return p.returncode or 0, out.decode(errors="replace")


class BluetoothAdapter(Adapter):
    protocol = "bluetooth"
    label = "Bluetooth"
    pair_kind = "scan"
    refresh_seconds = 30

    def __init__(self, hub, runner: Runner = run_bluetoothctl, scanner_factory=None):
        super().__init__(hub)
        self.run_ctl = runner
        self.scanner_factory = scanner_factory
        self.found: dict[str, dict] = {}         # nearby, not paired: mac -> {"name", "icon"}

    async def run(self) -> None:
        rc, out = await self.run_ctl("show", timeout=10)
        if rc != 0 or "Controller" not in out:
            raise ConnectionError("no Bluetooth adapter found" if rc != 127 else out)
        if "Powered: yes" not in out:
            await self.run_ctl("power", "on", timeout=10)
        self.state, self.detail = "connected", ""
        scanner = await self._start_ble()
        try:
            while True:
                await self.refresh()
                await asyncio.sleep(self.refresh_seconds)
        finally:
            if scanner is not None:
                await scanner.stop()

    async def _start_ble(self):
        try:
            factory = self.scanner_factory
            if factory is None:
                from bleak import BleakScanner
                factory = lambda cb: BleakScanner(detection_callback=cb, scanning_mode="active")  # noqa: E731
            scanner = factory(self.on_advertisement)
            await scanner.start()
            return scanner
        except Exception as e:  # noqa: BLE001 - BLE sensors are optional; peripherals still work
            self.detail = f"BLE sensor listening unavailable: {e}"
            return None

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
        rc, out = await self.run_ctl("devices", "Paired", timeout=10)
        if rc != 0:
            return
        current = set()
        for mac, name in parse_devices(out):
            info = parse_info((await self.run_ctl("info", mac, timeout=10))[1])
            caps = {"connected": cap("connected")}
            if info.get("Battery Percentage"):
                caps["battery"] = cap("battery")
            state: dict[str, Any] = {"connected": info.get("Connected") == "yes"}
            m = re.search(r"\((\d+)\)", info.get("Battery Percentage", ""))
            if m:
                state["battery"] = int(m.group(1))
            self.hub.upsert(DeviceInfo(self.protocol, mac, info.get("Alias") or name, caps,
                                       kind=kind_from_icon(info.get("Icon", "")), state=state,
                                       model=info.get("Icon", "").replace("-", " ").capitalize()))
            current.add(mac)
        # BTHome sensors are heard, not paired, so they're never in bluetoothctl's paired list.
        self.hub.sync_protocol(self.protocol, current,
                               keep=lambda d: d.get("manufacturer") == "BTHome")

    async def scan(self, seconds: int = 10) -> list[dict]:
        self.require_connected()
        rc, out = await self.run_ctl("--timeout", str(seconds), "scan", "on", timeout=seconds + 5)
        paired = {m for m, _ in parse_devices((await self.run_ctl("devices", "Paired", timeout=10))[1])}
        found = []
        for mac, name in parse_devices(out):
            if mac in paired or re.fullmatch(r"[0-9A-F-]{17}", name.replace(":", "-")):
                continue          # skip ones already paired, and ones only known by their address
            self.found[mac] = {"name": name}
            found.append({"address": mac, "name": name})
        return found

    async def pair(self, params: dict) -> dict:
        self.require_connected()
        if params.get("scan"):
            return {"status": "found", "nearby": await self.scan(int(params.get("seconds", 10)))}
        mac = str(params.get("address", "")).upper()
        if not MAC_RE.match(mac):
            raise AdapterError("Pick a device from the scan first")
        rc, out = await self.run_ctl("--agent", "NoInputNoOutput", "pair", mac, timeout=40)
        if rc != 0 or ("Pairing successful" not in out and "AlreadyExists" not in out):
            raise AdapterError("Pairing didn't complete. Make sure the device is in pairing mode "
                               "(usually hold its power or Bluetooth button until the light flashes).")
        await self.run_ctl("trust", mac, timeout=10)
        await self.run_ctl("connect", mac, timeout=20)
        await self.refresh()
        return {"status": "added", "devices": [f"{self.protocol}:{mac}"]}

    async def set(self, native_id: str, changes: dict) -> None:
        self.require_connected()
        if "connected" not in changes:
            raise AdapterError("Bluetooth sensors only report readings")
        rc, out = await self.run_ctl("connect" if changes["connected"] else "disconnect", native_id, timeout=20)
        ok = "successful" in out.lower() or "Connected: yes" in out or rc == 0
        if not ok:
            raise AdapterError("The device didn't respond. Is it switched on and nearby?")
        self.hub.update_state(f"{self.protocol}:{native_id}", {"connected": bool(changes["connected"])})

    async def remove(self, native_id: str) -> None:
        if MAC_RE.match(native_id) and self.state == "connected":
            await self.run_ctl("remove", native_id, timeout=10)

