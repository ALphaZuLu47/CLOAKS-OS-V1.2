"""One device model for every protocol.

Each adapter (Zigbee, Z-Wave, Matter, Bluetooth, Wi-Fi) reads what a device
says it can do and maps it onto these capabilities. The shell, voice commands,
scenes and automations only ever see capabilities, so a Zigbee bulb, a Matter
bulb and a Wi-Fi bulb are controlled the same way.

Units are fixed: temperatures in °C, brightness/position/speed in percent,
colour temperature in kelvin, colour as #rrggbb.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# name -> (type, writable by default, extra spec)
CAPABILITIES: dict[str, dict[str, Any]] = {
    "power":       {"type": "bool", "label": "Power"},
    "brightness":  {"type": "number", "label": "Brightness", "min": 0, "max": 100, "unit": "%"},
    "color_temp":  {"type": "number", "label": "Colour temperature", "min": 2200, "max": 6500, "unit": "K"},
    "color":       {"type": "color", "label": "Colour"},
    "position":    {"type": "number", "label": "Position", "min": 0, "max": 100, "unit": "%"},
    "cover":       {"type": "enum", "label": "Cover", "options": ["open", "close", "stop"]},
    "lock":        {"type": "enum", "label": "Lock", "options": ["locked", "unlocked"]},
    "mode":        {"type": "enum", "label": "Mode", "options": ["off", "heat", "cool", "auto"]},
    "target_temp": {"type": "number", "label": "Target", "min": 5, "max": 35, "step": 0.5, "unit": "°C"},
    "fan_speed":   {"type": "number", "label": "Fan speed", "min": 0, "max": 100, "unit": "%"},
    # Read-only
    "temperature": {"type": "number", "label": "Temperature", "unit": "°C", "readonly": True},
    "humidity":    {"type": "number", "label": "Humidity", "unit": "%", "readonly": True},
    "illuminance": {"type": "number", "label": "Light level", "unit": "lx", "readonly": True},
    "co2":         {"type": "number", "label": "CO₂", "unit": "ppm", "readonly": True},
    "power_w":     {"type": "number", "label": "Power use", "unit": "W", "readonly": True},
    "energy_kwh":  {"type": "number", "label": "Energy", "unit": "kWh", "readonly": True},
    "battery":     {"type": "number", "label": "Battery", "unit": "%", "readonly": True},
    "motion":      {"type": "bool", "label": "Motion", "readonly": True},
    "contact":     {"type": "bool", "label": "Open", "readonly": True},   # True = open
    "leak":        {"type": "bool", "label": "Leak", "readonly": True},
    "smoke":       {"type": "bool", "label": "Smoke", "readonly": True},
    "button":      {"type": "event", "label": "Button", "readonly": True},
    "connected":   {"type": "bool", "label": "Connected"},                # Bluetooth peripherals
}

KINDS = ["lock", "thermostat", "cover", "light", "fan", "plug", "speaker", "sensor", "button", "other"]


def cap(name: str, **overrides) -> dict:
    """A capability spec, starting from the defaults above."""
    if name not in CAPABILITIES:
        raise KeyError(name)
    spec = {**CAPABILITIES[name], **overrides}
    spec["writable"] = not spec.pop("readonly", False) if "writable" not in overrides else overrides["writable"]
    return spec


def kind_for(caps: dict[str, dict], hint: str | None = None) -> str:
    if hint in KINDS:
        return hint
    if "lock" in caps:
        return "lock"
    if "target_temp" in caps or "mode" in caps:
        return "thermostat"
    if "position" in caps or "cover" in caps:
        return "cover"
    if "brightness" in caps or "color" in caps or "color_temp" in caps:
        return "light"
    if "fan_speed" in caps:
        return "fan"
    if "power" in caps:
        return "plug"
    if "button" in caps:
        return "button"
    if any(not c.get("writable") for c in caps.values()):
        return "sensor"
    return "other"


HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def coerce(name: str, spec: dict, value: Any) -> Any:
    """Validate a value someone wants to set; returns the normalised value."""
    if not spec.get("writable"):
        raise ValueError(f"{spec.get('label', name)} can't be changed")
    t = spec["type"]
    if t == "bool":
        if isinstance(value, str):
            v = value.lower()
            if v in ("on", "true", "1", "yes"):
                return True
            if v in ("off", "false", "0", "no"):
                return False
            raise ValueError(f"{name} must be on or off")
        return bool(value)
    if t == "number":
        try:
            v = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{name} must be a number") from None
        lo, hi = spec.get("min"), spec.get("max")
        if lo is not None:
            v = max(lo, v)
        if hi is not None:
            v = min(hi, v)
        step = spec.get("step", 1)
        v = round(round(v / step) * step, 2)
        return int(v) if float(v).is_integer() and step >= 1 else v
    if t == "enum":
        v = str(value).lower()
        if v not in spec.get("options", []):
            raise ValueError(f"{name} must be one of {', '.join(spec.get('options', []))}")
        return v
    if t == "color":
        v = str(value)
        if not HEX_RE.match(v):
            raise ValueError("colour must look like #ff8800")
        return v.lower()
    raise ValueError(f"{name} can't be set")


@dataclass
class DeviceInfo:
    """What an adapter reports about a device."""
    protocol: str
    native_id: str
    name: str
    caps: dict[str, dict]
    manufacturer: str = ""
    model: str = ""
    kind: str | None = None
    state: dict[str, Any] = field(default_factory=dict)
    available: bool = True

    @property
    def id(self) -> str:
        return f"{self.protocol}:{self.native_id}"


# --- colour helpers shared by adapters ---------------------------------------
def kelvin_to_mired(k: float) -> int:
    return round(1_000_000 / max(k, 1))


def mired_to_kelvin(m: float) -> int:
    return round(1_000_000 / max(m, 1) / 50) * 50


def hex_to_hs(h: str) -> tuple[float, float]:
    import colorsys
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    hv, sv, _v = colorsys.rgb_to_hsv(r, g, b)
    return round(hv * 360, 1), round(sv * 100, 1)


def hs_to_hex(hue: float, sat: float) -> str:
    import colorsys
    r, g, b = colorsys.hsv_to_rgb((hue % 360) / 360, max(0, min(sat, 100)) / 100, 1)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def xy_to_hex(x: float, y: float) -> str:
    """CIE xy (as Zigbee lights report colour) to an approximate sRGB hex at full brightness."""
    if y <= 0:
        return "#ffffff"
    z = 1 - x - y
    X, Y, Z = x / y, 1.0, z / y
    r = X * 3.2406 - Y * 1.5372 - Z * 0.4986
    g = -X * 0.9689 + Y * 1.8758 + Z * 0.0415
    b = X * 0.0557 - Y * 0.2040 + Z * 1.0570
    m = max(r, g, b, 1e-9)
    out = []
    for c in (r / m, g / m, b / m):
        c = max(0.0, c)
        c = 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
        out.append(round(max(0, min(1, c)) * 255))
    return "#%02x%02x%02x" % tuple(out)
