"""Everything plugged in by USB, in plain words: read from Linux's own list (/sys/bus/usb), so nothing needs installing."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

NAMES = ("/usr/share/misc/usb.ids", "/var/lib/usbutils/usb.ids", "/usr/share/hwdata/usb.ids")
# Sticks CLOAK starts a smart home radio on: the same names as in os/overlay/usr/lib/cloak/radio-run
ZIGBEE = re.compile(r"zigbee|conbee|raspbee|sonoff|cc2652|cc1352|efr32|skyconnect|zbt-1|slzb|tubeszb|elelabs|ezsp|zbdongle", re.I)
ZWAVE = re.compile(r"z-wave|zwave|zooz|zst|aeotec|z-stick|800_series|700_series|uzb|razberry|0658_0200", re.I)


def _read(f: Path) -> str:
    try:
        return f.read_text(errors="replace").strip()
    except OSError:
        return ""


@lru_cache(maxsize=1)
def _ids() -> dict[str, str]:
    """Makers and products by number, for devices that don't say their own name."""
    out, vendor = {}, ""
    for p in NAMES:
        try:
            lines = Path(p).read_text(errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if m := re.match(r"([0-9a-f]{4})  (.+)", line):
                vendor = m[1]
                out[vendor] = m[2]
            elif vendor and (m := re.match(r"\t([0-9a-f]{4})  (.+)", line)):
                out[f"{vendor}:{m[1]}"] = m[2]
            elif line.startswith("C "):
                break
        break
    return out


def _sound(dev: Path, asound: Path) -> tuple[bool, bool]:
    """(has a microphone, has a speaker)."""
    at, mic, out = f"{int(_read(dev / 'busnum') or 0):03d}/{int(_read(dev / 'devnum') or 0):03d}", False, False
    for card in asound.glob("card[0-9]*"):
        if _read(card / "usbbus") == at:
            mic, out = mic or any(card.glob("pcm*c")), out or any(card.glob("pcm*p"))
    return mic, out


def list_devices(root: Path = Path("/sys/bus/usb/devices"), by_id: Path = Path("/dev/serial/by-id"), asound: Path = Path("/proc/asound")) -> list[dict]:
    ports = {}
    try:
        for link in by_id.iterdir():
            ports[link.resolve().name] = link.name
    except OSError:
        pass
    out = []
    for dev in sorted(root.glob("*")) if root.is_dir() else []:
        vid, pid = _read(dev / "idVendor"), _read(dev / "idProduct")
        if not vid or ":" in dev.name or _read(dev / "bDeviceClass") == "09":      # hubs are only in between
            continue
        parts = [(_read(i / "bInterfaceClass"), _read(i / "bInterfaceSubClass"), _read(i / "bInterfaceProtocol"), i) for i in dev.glob(dev.name + ":*")]
        classes = {p[0] for p in parts}
        maker, product = _read(dev / "manufacturer"), _read(dev / "product")
        ids = _ids()
        name = product or ids.get(f"{vid}:{pid}") or (maker or ids.get(vid, "")) + " device"
        if vid == "303a" and "jtag" in name.lower():
            name = "ESP32 board"
        if maker and len(name) < 9 and maker.lower() not in name.lower():           # "Ultra" -> "SanDisk Ultra"
            name = f"{maker} {name}"
        ttys = sorted({t.name for *_, i in parts for t in [*i.glob("ttyUSB*"), *i.glob("tty/ttyACM*")]})
        link = next((ports[t] for t in ttys if t in ports), "")
        what, kind, note = _what(dev, classes, parts, ttys, f"{link} {maker} {product} {vid}_{pid}", vid, pid, asound)
        out.append({"id": dev.name, "name": re.sub(r"\s+", " ", name.strip()) or "USB device", "maker": maker or ids.get(vid, ""), "kind": kind, "what": what,
                    "note": note, "port": "/dev/serial/by-id/" + link if link else "", "number": f"{vid}:{pid}",
                    "builtin": _read(dev / "removable") == "fixed"})
    rank = ["microphone", "sound", "zigbee", "zwave", "serial", "camera", "storage", "phone", "keyboard", "mouse", "touch"]
    return sorted(out, key=lambda d: (d["builtin"], rank.index(d["kind"]) if d["kind"] in rank else 99, d["name"]))


def _what(dev: Path, classes: set[str], parts: list, ttys: list[str], text: str, vid: str, pid: str, asound: Path) -> tuple[str, str, str]:
    if ttys or (vid in ("10c4", "1a86", "0403", "0658") and not classes & {"01", "03", "08", "0e"}):
        if ZWAVE.search(text):
            return "Z-Wave stick", "zwave", ""
        if ZIGBEE.search(text):
            return "Zigbee stick", "zigbee", ""
        if vid == "303a":
            return "Could be a CLOAK radar module", "serial", ""
        return "Serial adapter or smart home stick", "serial", "" if ttys else "Linux has no driver for it"
    if "01" in classes:
        mic, out = _sound(dev, asound)
        if "0e" in classes:
            return "Camera with a microphone" if mic else "Camera", "camera", ""
        return ("Headset or sound card with a microphone", "microphone", "") if mic and out else ("Microphone", "microphone", "") if mic else ("Speaker or sound card", "sound", "")
    if "0e" in classes:
        return "Camera", "camera", ""
    if "08" in classes:
        return "Drive or memory card", "storage", ""
    if "06" in classes:
        return "Phone or camera", "phone", ""
    if "07" in classes:
        return "Printer", "printer", ""
    if "03" in classes:
        pro = {p[2] for p in parts if p[0] == "03"}
        return ("Keyboard and mouse", "keyboard", "") if {"01", "02"} <= pro else ("Keyboard", "keyboard", "") if "01" in pro else ("Mouse or touchpad", "mouse", "") if "02" in pro \
            else ("Touch screen or controller", "touch", "")
    if "e0" in classes:
        return "Bluetooth or wireless adapter", "wireless", ""
    if any((p[3] / "net").is_dir() for p in parts):
        return "Network adapter", "network", ""
    return "USB device", "other", ""
