"""/api/v1/system/bluetooth, /usb and /sound: what is connected to this device, for Settings.

* Bluetooth: search, pair, connect, forget. The work is in home/bluez.py; paired things are also
  devices in CLOAK HOME (home/adapters/bluetooth.py). A speaker that gets connected becomes the
  one CLOAK plays through.
* USB: everything plugged in, what it is, and whether CLOAK is using it (a microphone that is the
  chosen one, a Zigbee or Z-Wave stick whose radio is running).
* Sound: the speaker and the microphone in use, and a test for each.
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..core import Core, get_core, require
from ..hal import sound, usb
from ..home.adapters.base import AdapterError

router = APIRouter(prefix="/system", tags=["peripherals"])
LOOK = Depends(require("system:read"))
CHANGE = Depends(require("system:basic"))
running: set[asyncio.Task] = set()


def _adapter(core: Core, name: str):
    return core.modules["home"].adapters.get(name)


def _bluetooth(core: Core):
    a = _adapter(core, "bluetooth")
    if a is None or not hasattr(a, "bluez"):
        raise HTTPException(503, "Bluetooth isn't available here")
    return a


def _status(a) -> dict:
    show = lambda d: {k: d[k] for k in ("address", "name", "kind", "sound", "connected", "battery", "signal")}  # noqa: E731
    return {"ready": a.state == "connected", "reason": "" if a.state == "connected" else a.detail or "Starting…", "searching": a.searching,
            "message": a.message, "detail": a.why, "nearby": [show(d) for d in a.nearby], "unnamed": a.unnamed, "paired": [show(d) for d in a.paired]}


class AddressIn(BaseModel):
    address: str = Field(pattern=r"^[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}$")


class SoundIn(BaseModel):
    kind: str = Field(pattern=r"^(output|input)$")
    node: str = Field(max_length=200)


@router.get("/bluetooth")
def bluetooth(_=LOOK, core: Core = Depends(get_core)):
    return _status(_bluetooth(core))


@router.post("/bluetooth/search", status_code=202)
async def bluetooth_search(_=CHANGE, core: Core = Depends(get_core)):
    """Starts a search. What it finds appears in GET /bluetooth as it goes."""
    a = _bluetooth(core)
    if a.state != "connected":
        raise HTTPException(503, a.detail or "Bluetooth isn't ready yet")
    if not a.searching:
        async def go():
            try:
                await a.scan()
            except AdapterError:
                pass                                # the message is kept for the page
        t = asyncio.create_task(go(), name="bluetooth-search")
        running.add(t)                              # asyncio itself doesn't hold on to it
        t.add_done_callback(running.discard)
    return {"searching": True}


async def play_through(address: str, patience: float = 10) -> bool:
    """Once a Bluetooth speaker is connected, PipeWire needs a moment to make an output of it. Then use it."""
    for _ in range(max(1, int(patience / 0.5))):
        d = next((x for x in (await asyncio.to_thread(sound.devices))["output"] if x["address"] == address.upper()), None)
        if d:
            return not await asyncio.to_thread(sound.use, "output", d["node"])
        if not sound.available():
            return False
        await asyncio.sleep(0.5)
    return False


@router.post("/bluetooth/pair")
async def bluetooth_pair(body: AddressIn, _=CHANGE, core: Core = Depends(get_core)):
    a = _bluetooth(core)
    try:
        r = await a.pair({"address": body.address})
    except AdapterError as e:
        raise HTTPException(409, str(e)) from None
    if r["sound"]:
        a.message = f"{r['name'] or 'The speaker'} is connected, and CLOAK plays through it now" if await play_through(r["address"]) else \
            f"{r['name'] or 'The speaker'} is paired, but it hasn't shown up as a speaker yet. Try Disconnect, then Connect"
    return _status(a)


@router.post("/bluetooth/connect")
async def bluetooth_connect(body: AddressIn, _=CHANGE, core: Core = Depends(get_core)):
    a = _bluetooth(core)
    try:
        await a.set(body.address.upper(), {"connected": True})
    except AdapterError as e:
        raise HTTPException(409, str(e)) from None
    await a.refresh()
    d = next((x for x in a.paired if x["address"] == body.address.upper()), None)
    if d and d["sound"]:
        await play_through(d["address"])
    a.message, a.why = f"{d['name']} is connected" if d else "", ""
    return _status(a)


@router.post("/bluetooth/disconnect")
async def bluetooth_disconnect(body: AddressIn, _=CHANGE, core: Core = Depends(get_core)):
    a = _bluetooth(core)
    try:
        await a.set(body.address.upper(), {"connected": False})
    except AdapterError as e:
        raise HTTPException(409, str(e)) from None
    await a.refresh()
    a.message, a.why = "", ""
    return _status(a)


@router.post("/bluetooth/forget")
async def bluetooth_forget(body: AddressIn, _=CHANGE, core: Core = Depends(get_core)):
    a = _bluetooth(core)
    await a.remove(body.address.upper())
    await a.refresh()
    a.message, a.why = "", ""
    return _status(a)


@router.get("/usb")
async def usb_devices(_=LOOK, core: Core = Depends(get_core)):
    """Everything plugged in, and what CLOAK does with it."""
    found, snd = await asyncio.gather(asyncio.to_thread(usb.list_devices), asyncio.to_thread(sound.devices))
    for d in found:
        d["status"] = d.pop("note")
        d["ok"] = not d["status"]
        if d["kind"] in ("zigbee", "zwave"):
            a = _adapter(core, d["kind"])
            if a is not None and a.state == "connected":
                d["status"], d["ok"] = "Working", True
            else:
                d["status"], d["ok"] = "Found, its radio isn't running yet" if a is None or a.state != "connecting" else "Found, starting…", False
        elif d["kind"] in ("microphone", "sound", "camera"):
            # PipeWire names a USB device after its maker and product, with underscores
            tag = "_".join((d["maker"] + " " + d["name"]).split()).lower()
            for kind in ("input", "output"):
                node = next((n for n in snd[kind] if n["via"] == "usb" and (d["name"].lower() in n["name"].lower() or tag in n["node"].lower()
                                                                           or "_".join(d["name"].split()).lower() in n["node"].lower())), None)
                if node:
                    d[kind] = {"node": node["node"], "current": node["current"]}
    return {"devices": found}


@router.get("/sound")
async def sound_devices(_=LOOK):
    return {"available": sound.available(), **await asyncio.to_thread(sound.devices)}


@router.put("/sound")
async def choose_sound(body: SoundIn, _=CHANGE):
    if wrong := await asyncio.to_thread(sound.use, body.kind, body.node):
        raise HTTPException(409, wrong)
    return {"available": True, **await asyncio.to_thread(sound.devices)}


@router.post("/sound/test")
async def test_sound(body: SoundIn, _=CHANGE):
    return await asyncio.to_thread(sound.test, body.kind, body.node)
