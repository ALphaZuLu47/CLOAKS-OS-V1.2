"""Talks to BlueZ, the Linux Bluetooth system, over its own interface (D-Bus).

CLOAK used to read what the `bluetoothctl` command prints. That took signal-strength lines for
names, and it couldn't tell apart the two ways a modern speaker announces itself:

* its sound side (Bluetooth Classic), which is what has to be paired to play music, and
* a beacon for the maker's phone app (Bluetooth Low Energy), with the same name but another
  address. Pairing with that one fails, or pairs without sound.

So devices with the same name are shown once, the sound side is the one that gets paired, and
if only the beacon was heard CLOAK goes looking for the sound side first.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Callable
from typing import Any

log = logging.getLogger("cloak.bluetooth")

BLUEZ, ADAPTER, DEVICE, BATTERY = "org.bluez", "org.bluez.Adapter1", "org.bluez.Device1", "org.bluez.Battery1"
AGENT, AGENT_PATH = "org.bluez.Agent1", "/org/cloak/agent"
SOUND = {"110b", "110a", "110d", "1108", "111e", "1131", "184e", "1844"}     # audio sink, headset, hands-free, LE audio
INPUT = {"1124", "1812"}                                                     # keyboards, mice, remotes, controllers
ADDRESS = re.compile(r"(?:[0-9A-F]{2}[:-]){5}[0-9A-F]{2}", re.I)
KINDS = {"audio": "speaker", "input-keyboard": "keyboard", "input-mouse": "mouse", "input-gaming": "controller",
         "input-tablet": "tablet", "phone": "phone", "computer": "computer", "printer": "printer", "camera-photo": "camera",
         "multimedia-player": "speaker"}

# What BlueZ says when it doesn't work, in words that help
WHY = [
    (r"AuthenticationTimeout", "It didn't answer in time. Put it in pairing mode again and keep it close"),
    (r"Authentication(Failed|Rejected|Canceled)", "It turned the pairing down. It may still be connected to a phone: turn Bluetooth off on that phone, "
                                                  "put the device in pairing mode again and retry"),
    (r"page-timeout|ConnectionAttemptFailed|Page Timeout|host-down|Host is down", "It didn't answer. Keep it close and in pairing mode, and turn Bluetooth off on phones it knows"),
    (r"profile-unavailable|Protocol not available", "It's paired, but CLOAK's sound system wasn't ready for it. Restart CLOAK, then press Connect"),
    (r"busy|InProgress|Operation already in progress", "Bluetooth is busy. Wait a few seconds and try again"),
    (r"NotReady|Blocked|rfkill", "Bluetooth is switched off on this device"),
    (r"refused", "It refused the connection. It may be connected to another phone or computer"),
    (r"NoReply|Timeout|timed out", "It took too long to answer"),
]


class BlueZError(Exception):
    """`str()` is for people; `.detail` is BlueZ's own answer, shown small under it."""

    def __init__(self, message: str, detail: str = ""):
        super().__init__(message)
        self.detail = detail


def explain(detail: str) -> str:
    return next((w for pattern, w in WHY if re.search(pattern, detail, re.I)), "Pairing didn't work")


def describe(path: str, ifaces: dict[str, dict]) -> dict:
    """One BlueZ device as CLOAK shows it."""
    d = ifaces[DEVICE]
    uuids = {str(u)[4:8].lower() for u in d.get("UUIDs") or []}
    icon, cls = str(d.get("Icon") or ""), int(d.get("Class") or 0)
    sound = bool(uuids & SOUND) or icon.startswith("audio") or (cls >> 8) & 0x1F == 4
    name = str(d.get("Name") or "") or str(d.get("Alias") or "")
    if ADDRESS.fullmatch(name.strip()):
        name = ""
    kind = "speaker" if sound else next((k for i, k in KINDS.items() if icon.startswith(i)), "") or ("controller" if uuids & INPUT else "other")
    return {"path": path, "address": str(d.get("Address", "")).upper(), "name": re.sub(r"[\x00-\x1f\x7f]", "", name).strip(), "kind": kind, "sound": sound,
            "beacon": not cls and not sound and not uuids & INPUT and not icon.startswith("input"),
            "paired": bool(d.get("Paired")), "connected": bool(d.get("Connected")), "signal": d.get("RSSI"),
            "battery": (ifaces.get(BATTERY) or {}).get("Percentage")}


def same_thing(a: dict, b: dict) -> bool:
    """The sound side and the app beacon of one device: the same name, or nearly the same address."""
    if a["name"] and a["name"].lower() == b["name"].lower():
        return True
    return sum(x == y for x, y in zip(a["address"].split(":"), b["address"].split(":"), strict=False)) >= 4


def tidy(devices: list[dict]) -> tuple[list[dict], int]:
    """(nearby devices with a name, each once and the most useful side of it; how many had no name)."""
    best: dict[str, dict] = {}
    unnamed = 0
    rank = lambda d: (d["sound"], not d["beacon"], d["signal"] or -999)  # noqa: E731
    for d in devices:
        if d["paired"]:
            continue
        if not d["name"]:
            unnamed += 1
            continue
        k = d["name"].lower()
        if k not in best or rank(d) > rank(best[k]):
            best[k] = d
    mine = [d["name"].lower() for d in devices if d["paired"]]
    return sorted((d for k, d in best.items() if k not in mine), key=lambda d: (not d["sound"], -(d["signal"] or -999), d["name"])), unnamed


class BlueZ:
    def __init__(self) -> None:
        self.bus = None
        self.lock = asyncio.Lock()                  # one search or pairing at a time
        self.known: dict[str, dict] = {}            # heard in the last search: address -> device
        self.pairing = ""                           # the path being paired: the only one the agent says yes to
        self.say: Callable[[str], None] = lambda _t: None

    # -- the bus ---------------------------------------------------------------
    async def _open(self):
        if self.bus is None or not self.bus.connected:
            from dbus_fast import BusType
            from dbus_fast.aio import MessageBus
            self.bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
            self.bus.add_message_handler(self._agent)
        return self.bus

    async def call(self, path: str, iface: str, member: str, sig: str = "", body: list | None = None, timeout: float = 10) -> list:
        from dbus_fast import Message, MessageType
        try:
            bus = await self._open()
            r = await asyncio.wait_for(bus.call(Message(destination=BLUEZ, path=path, interface=iface, member=member, signature=sig, body=body or [])), timeout)
        except asyncio.TimeoutError as e:
            raise BlueZError(explain("Timeout"), f"{member}: no answer in {timeout:g} s") from e
        except (OSError, EOFError) as e:
            self.bus = None
            raise BlueZError("The Bluetooth system isn't running", f"{type(e).__name__}: {e}") from e
        if r.message_type == MessageType.ERROR:
            detail = f"{r.error_name}: {r.body[0] if r.body else ''}".strip(": ")
            if "ServiceUnknown" in detail or "NameHasNoOwner" in detail:
                raise BlueZError("The Bluetooth system isn't running", detail)
            raise BlueZError(explain(detail), detail)
        return r.body

    async def set(self, path: str, iface: str, key: str, sig: str, value: Any) -> None:
        from dbus_fast import Variant
        await self.call(path, "org.freedesktop.DBus.Properties", "Set", "ssv", [iface, key, Variant(sig, value)])

    async def objects(self) -> dict[str, dict]:
        from dbus_fast.unpack import unpack_variants
        return unpack_variants((await self.call("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects"))[0])

    async def adapter(self) -> tuple[str, dict]:
        for path, ifaces in sorted((await self.objects()).items()):
            if ADAPTER in ifaces:
                return path, ifaces[ADAPTER]
        raise BlueZError("No Bluetooth found in this device", "no adapter")

    async def devices(self) -> list[dict]:
        return [describe(p, i) for p, i in (await self.objects()).items() if DEVICE in i]

    async def power(self, on: bool = True) -> None:
        path, a = await self.adapter()
        if bool(a.get("Powered")) != on:
            await self.set(path, ADAPTER, "Powered", "b", on)

    # -- searching -------------------------------------------------------------
    async def _listen(self, transport: str, seconds: float, until: Callable[[list[dict]], dict | None] = lambda _d: None,
                      heard: Callable[[list[dict]], None] | None = None) -> dict | None:
        """Search for a while. Stops early when `until` finds what it wants."""
        from dbus_fast import Variant
        path, _ = await self.adapter()
        await self.call(path, ADAPTER, "SetDiscoveryFilter", "a{sv}", [{"Transport": Variant("s", transport)}])
        try:
            await self.call(path, ADAPTER, "StartDiscovery")
        except BlueZError as e:
            if "InProgress" not in e.detail:
                raise
        end = time.monotonic() + seconds
        try:
            while True:
                now = await self.devices()
                for d in now:
                    if d["signal"] is not None or d["address"] not in self.known:
                        self.known[d["address"]] = d
                if heard:
                    heard(list(self.known.values()))
                if (hit := until(now)) or time.monotonic() >= end:
                    return hit
                await asyncio.sleep(min(1.0, seconds / 4))
        finally:
            try:
                await self.call(path, ADAPTER, "StopDiscovery")
            except BlueZError:
                pass

    async def search(self, seconds: float = 16, heard: Callable[[list[dict]], None] | None = None) -> list[dict]:
        """Both kinds of Bluetooth, one after the other: speakers are only heard in the first part."""
        async with self.lock:
            await self.power(True)
            self.known = {d["address"]: d for d in await self.devices() if d["paired"]}
            await self._listen("bredr", seconds * 0.7, heard=heard)
            await self._listen("le", seconds * 0.3, heard=heard)
            return list(self.known.values())

    # -- pairing ---------------------------------------------------------------
    async def _find(self, address: str, patience: float) -> dict:
        """The device to pair for what someone tapped, heard again if BlueZ already forgot it (it does after 30 s)."""
        wanted = self.known.get(address) or {"address": address, "name": "", "beacon": False, "sound": False}

        def side(now: list[dict], sound_only: bool) -> dict | None:
            hits = [d for d in now if d["address"] == address or same_thing(d, wanted)]
            good = [d for d in hits if d["sound"] or not d["beacon"]]
            return max(good or ([] if sound_only else hits), key=lambda d: (d["sound"], d["address"] == address), default=None)

        now = await self.devices()
        if hit := side(now, sound_only=True):
            return hit
        if wanted["beacon"] or not any(d["address"] == address for d in now):
            self.say("Looking for it…")
            if hit := await self._listen("bredr", patience, lambda d: side(d, True)):
                return hit
            if not wanted["beacon"]:
                await self._listen("le", patience / 2, lambda d: side(d, False))
        if hit := side(await self.devices(), sound_only=False):
            if hit["beacon"] and not hit["sound"]:
                log.info("only the beacon of %s was heard", hit["address"])
            return hit
        raise BlueZError("It isn't answering any more. Put it in pairing mode again, then search", f"{address} not heard")

    async def pair(self, address: str, patience: float = 14) -> dict:
        async with self.lock:
            await self.power(True)
            d = await self._find(address, patience)
            await self.call("/org/bluez", "org.bluez.AgentManager1", "RegisterAgent", "os", [AGENT_PATH, "KeyboardDisplay"])
            try:
                if not d["paired"]:
                    d = await self._pair(d, patience)
                await self.set(d["path"], DEVICE, "Trusted", "b", True)
                self.say("Connecting…")
                await self._connect(d["path"])
            finally:
                self.pairing = ""
                try:
                    await self.call("/org/bluez", "org.bluez.AgentManager1", "UnregisterAgent", "o", [AGENT_PATH])
                except BlueZError:
                    pass
            return next((x for x in await self.devices() if x["address"] == d["address"]), d)

    async def _pair(self, d: dict, patience: float) -> dict:
        for turn in (1, 2):
            self.pairing = d["path"]
            self.say(f"Pairing with {d['name'] or d['address']}…")
            try:
                await self.call(d["path"], DEVICE, "Pair", timeout=45)
                return d
            except BlueZError as e:
                log.info("pairing %s (%s): %s", d["address"], "sound" if d["sound"] else "beacon" if d["beacon"] else d["kind"], e.detail)
                if "AlreadyExists" in e.detail:
                    return d
                if d["beacon"]:
                    raise BlueZError("CLOAK only hears this device's phone-app signal, not its sound. Put it in pairing mode again "
                                     "(hold its Bluetooth button until the light flashes), turn Bluetooth off on your phone, then search", e.detail) from e
                if turn == 2 or "NotReady" in e.detail:
                    raise
                # A half-finished earlier try can leave a wrong key behind: forget it and hear the device afresh
                address = d["address"]
                try:
                    path, _ = await self.adapter()
                    await self.call(path, ADAPTER, "RemoveDevice", "o", [d["path"]])
                except BlueZError:
                    pass
                again = await self._listen("auto" if not d["sound"] else "bredr", patience, lambda now, a=address: next((x for x in now if x["address"] == a), None))
                if not again:
                    raise
                d = again
        return d

    async def _connect(self, path: str) -> None:
        for turn in (1, 2, 3):
            try:
                await self.call(path, DEVICE, "Connect", timeout=25)
                return
            except BlueZError as e:
                if "AlreadyConnected" in e.detail:
                    return
                if turn == 3:
                    raise BlueZError(str(e) if str(e) != "Pairing didn't work" else "It's paired, but didn't connect. Press Connect to try again", e.detail) from e
                await asyncio.sleep(1.5)

    async def _path(self, address: str) -> str:
        for d in await self.devices():
            if d["address"] == address:
                return d["path"]
        raise BlueZError("CLOAK doesn't know that device any more", f"{address} unknown")

    async def connect(self, address: str) -> None:
        async with self.lock:
            await self.power(True)
            await self._connect(await self._path(address))

    async def disconnect(self, address: str) -> None:
        await self.call(await self._path(address), DEVICE, "Disconnect", timeout=15)

    async def forget(self, address: str) -> None:
        path, _ = await self.adapter()
        await self.call(path, ADAPTER, "RemoveDevice", "o", [await self._path(address)])

    # -- the agent: BlueZ asks it things while pairing ----------------------------
    def _agent(self, m):
        from dbus_fast import Message, MessageType
        if m.message_type != MessageType.METHOD_CALL or m.interface != AGENT or m.path != AGENT_PATH:
            return None
        ours = bool(m.body) and m.body[0] == self.pairing
        if m.member in ("Release", "Cancel"):
            return Message.new_method_return(m)
        if not ours:
            return Message.new_error(m, "org.bluez.Error.Rejected", "Nobody asked for this")
        if m.member == "RequestPinCode":                    # old speakers and headsets
            return Message.new_method_return(m, "s", ["0000"])
        if m.member == "RequestPasskey":
            return Message.new_method_return(m, "u", [0])
        if m.member in ("DisplayPinCode", "DisplayPasskey"):
            self.say(f"Type {m.body[1]:06d} on the keyboard, then Enter" if isinstance(m.body[1], int) else f"Type {m.body[1]} on the keyboard, then Enter")
            return Message.new_method_return(m)
        if m.member in ("RequestConfirmation", "RequestAuthorization", "AuthorizeService"):
            return Message.new_method_return(m)             # someone just tapped this device here
        return Message.new_error(m, "org.bluez.Error.Rejected", "Not supported")
