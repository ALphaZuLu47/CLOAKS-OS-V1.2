"""/api/v1/system: settings, display, sound, time zone, network, session mode.

Settings are validated against SETTINGS below. Each one names the permission
needed to change it, so a child can change volume but not the time zone.
Settings with a hardware effect are applied through the HAL and the response
says plainly if the hardware is not available.
"""
from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Callable, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .. import display, hal, inputdev, looks
from ..common.auth import Principal
from ..core import Core, get_core, require

MIGRATIONS = [
    """
    CREATE TABLE settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    )
    """
]


def _int_range(lo: int, hi: int) -> Callable[[Any], int]:
    def check(v: Any) -> int:
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            raise ValueError(f"must be a whole number from {lo} to {hi}")
        return v
    return check


def _choice(*options: str) -> Callable[[Any], str]:
    def check(v: Any) -> str:
        if v not in options:
            raise ValueError(f"must be one of {', '.join(options)}")
        return v
    return check


def _bool(v: Any) -> bool:
    if not isinstance(v, bool):
        raise ValueError("must be true or false")
    return v


def _location(v: Any) -> dict | None:
    if v is None:
        return None
    try:
        name, lat, lon = str(v["name"])[:80], float(v["latitude"]), float(v["longitude"])
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError("must have name, latitude and longitude") from e
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("latitude or longitude out of range")
    return {"name": name, "latitude": lat, "longitude": lon}


def _layout(v: Any, extra: frozenset = frozenset(), sizes: str = "smlw") -> list:
    allowed = {"clock", "weather", "calendar", "tasks", "notes", "timers", "notifications", "media", "home",
               "nowplaying", "podcasts", "live"} | extra
    # widgets from installed extensions, and a shortcut widget for any installed app
    ext = re.compile(r"^(ext:[a-z][a-z0-9-]{2,31}:[a-z][a-z0-9-]{2,31}|app:[\w.+-]{1,120})$")
    if not isinstance(v, list) or len(v) > 48:
        raise ValueError("must be a list of up to 48 widgets")
    out = []
    for w in v:
        if not isinstance(w, dict) or (w.get("type") not in allowed and not ext.match(str(w.get("type", "")))):
            raise ValueError(f"each widget needs a type from {sorted(allowed)}")
        size = w.get("size", "m")
        if not isinstance(size, str) or len(size) != 1 or size not in sizes:
            raise ValueError(f"widget size must be one of {', '.join(sizes)}")
        out.append({"type": w["type"], "size": size})
    return out


def _tiles(v: Any) -> list | None:
    """The newer home screen's arrangement: more widgets, and tall (t) and large (x) sizes. None: the ready-made one."""
    if v is None:
        return None
    out = _layout(v, frozenset({"foryou", "lights", "climate", "cameras"}), "smtlxw")
    for w, given in zip(out, v, strict=True):
        look = given.get("look") or ""
        if look and look not in LOOKS:
            raise ValueError(f"a widget's look must be one of {', '.join(LOOKS)}")
        if look:
            w["look"] = look
    return out


# How a widget can look besides its own way (shell/ui/Home.qml says which ones each widget has)
LOOKS = ("card", "clear", "tint", "analog", "plan")


def _tiles_previous(v: Any) -> dict | None:
    """The arrangement before the last changes, for "Revert to previous". {"tiles": None} is the ready-made one."""
    if v is None:
        return None
    if not isinstance(v, dict) or set(v) != {"tiles"}:
        raise ValueError("must hold an arrangement")
    return {"tiles": _tiles(v["tiles"])}


def _timezone(v: Any) -> str:
    known = hal.list_timezones()
    if not isinstance(v, str) or (known and v not in known):
        raise ValueError("is not a known time zone")
    return v


def _local_url(v: Any) -> str:
    """The on-device model server must stay inside the home: this device or a private address."""
    import ipaddress
    from urllib.parse import urlparse
    if not isinstance(v, str):
        raise ValueError("must be a URL")
    u = urlparse(v)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("must be an http:// or https:// URL")
    host = u.hostname
    if host != "localhost":
        try:
            ip = ipaddress.ip_address(host)
        except ValueError as e:
            raise ValueError("must use this device (localhost) or a private IP address") from e
        if not (ip.is_loopback or ip.is_private) or ip.is_link_local:
            raise ValueError("must point to this device or another device on the home network")
    return v.rstrip("/")


def _public_url(v: Any) -> str:
    """Where phones reach CLOAK from outside (a Cloudflare Tunnel hostname). Empty = not set."""
    v = str(v or "").strip().rstrip("/")
    if v and not re.fullmatch(r"https://[a-z0-9.-]+\.[a-z]{2,}(:\d+)?", v, re.I):
        raise ValueError("Use the full https:// address of your tunnel, like https://cloak.example.com")
    return v


def _radar_address(v: Any) -> str:
    from .live import _own_test_house, home_address
    v = str(v or "").strip()
    if v:
        home_address(v.split(":")[0] if _own_test_house() else v)
    return v


def _choice_of(kind: str, nullable: bool = False) -> Callable[[Any], Any]:
    def check(v: Any):
        if v is None and nullable:
            return None
        if v not in looks.ids(kind):
            raise ValueError(f"must be one of the {kind} CLOAK offers")
        return v
    return check


def _accent(v: Any) -> str | None:
    if v is None:
        return None
    if not isinstance(v, str) or not re.match(looks.HEX_RE, v):
        raise ValueError("must be a colour like #E86F9A, or null for the theme's own")
    return v.upper()


def _wallpaper(v: Any) -> str:
    if isinstance(v, str) and (v in looks.ids("wallpapers") or re.fullmatch(r"photo:[0-9a-f]{16}", v)):
        return v
    raise ValueError("must be a wallpaper id or an imported photo")


def _wallpaper_or(*words: str) -> Callable[[Any], str]:
    return lambda v: v if v in words else _wallpaper(v)


def _model(v: Any) -> str:
    if not isinstance(v, str) or not 1 <= len(v) <= 100:
        raise ValueError("must be a model name")
    return v


DEFAULT_CHANNEL = "https://github.com/ALphaZuLu47/CLOAKS-OS-V1.2/releases/latest/download/latest.json"
DEFAULT_LAYOUT = [
    {"type": "clock", "size": "w"},
    {"type": "home", "size": "l"},
    {"type": "weather", "size": "m"},
    {"type": "calendar", "size": "m"},
    {"type": "tasks", "size": "m"},
    {"type": "notes", "size": "m"},
    {"type": "timers", "size": "s"},
    {"type": "notifications", "size": "s"},
]

# key: (default, validator, permission to change, HAL action or None)
def _osk(v):
    if v in ("auto", "always", "never"):
        return v
    raise ValueError('must be "auto", "always" or "never"')


def _upd_channel(v):
    from .updates import validate_channel
    return validate_channel(v)


def _upd_mode(v):
    from .updates import validate_mode
    return validate_mode(v)


SETTINGS: dict[str, tuple[Any, Callable, str, Callable | None]] = {
    "display.brightness": (80, _int_range(5, 100), "system:basic", hal.set_brightness),
    "display.sleep_minutes": (10, _int_range(0, 240), "system:basic", None),
    "display.night_dim": (True, _bool, "system:basic", None),
    # "auto" follows the screen (see cloak/display.py); a manual change must be confirmed
    "display.resolution": ("auto", display.validate_resolution, "system:basic", None),
    "display.scale": ("auto", display.validate_scale, "system:basic", None),
    # Updates (see modules/updates.py): where to look, and when to install
    "updates.channel_url": (DEFAULT_CHANNEL, _upd_channel, "system:admin", None),
    "updates.mode": ("ask", _upd_mode, "system:admin", None),
    # On-screen keyboard: "auto" hides it while a real keyboard is connected
    "input.onscreen_keyboard": ("auto", _osk, "system:basic", None),
    "display.rotation": ("landscape", display.validate_rotation, "system:basic", None),
    "display.text_size": (1.0, display.validate_text_size, "system:basic", None),
    "audio.volume": (50, _int_range(0, 100), "system:basic", hal.set_volume),
    "locale.timezone": ("UTC", lambda v: _timezone(v), "system:admin", hal.set_timezone),
    "locale.clock_24h": (False, _bool, "system:basic", None),
    "locale.units": ("metric", _choice("metric", "imperial"), "system:basic", None),
    "weather.location": (None, _location, "system:basic", None),
    "dashboard.layout": (DEFAULT_LAYOUT, _layout, "system:basic", None),      # the original look's home screen
    "dashboard.tiles": (None, _tiles, "system:basic", None),                  # the newer look's
    "dashboard.tiles_previous": (None, _tiles_previous, "system:basic", None),   # before the last changes
    "dashboard.nav": ("dock", _choice("dock", "side"), "system:basic", None),
    "appearance.interface": ("new", _choice("new", "original"), "system:basic", None),
    "appearance.reduce_motion": (False, _bool, "system:basic", None),
    # Each theme brings its own font and widget shapes; only the accent is adjustable.
    "appearance.theme": ("cloak", _choice_of("themes"), "system:basic", None),
    "appearance.accent": (None, _accent, "system:basic", None),
    "appearance.wallpaper": ("none", _wallpaper, "system:basic", None),
    "appearance.wallpaper_dim": (25, _int_range(0, 80), "system:basic", None),
    "appearance.wallpaper_night": ("", _wallpaper_or(""), "system:basic", None),      # another one after sunset, or ""
    "appearance.wallpaper_motion": (False, _bool, "system:basic", None),              # photos drift slowly
    "appearance.wallpaper_shuffle": ("off", _choice("off", "hour", "day"), "system:basic", None),
    # The resting screen: "black", "same" as the home screen, or its own
    "appearance.sleep_wallpaper": ("black", _wallpaper_or("black", "same"), "system:basic", None),
    "appearance.sleep_dim": (45, _int_range(0, 85), "system:basic", None),
    "dashboard.columns": (3, _int_range(3, 4), "system:basic", None),
    "assistant.provider": ("none", _choice("none", "local", "anthropic", "both"), "assistant:configure", None),
    # "auto" picks the smallest Claude model that suits each request (assistant.MODELS)
    "assistant.model": ("auto", _model, "assistant:configure", None),
    "assistant.local_url": ("http://127.0.0.1:8471/v1", _local_url, "assistant:configure", None),
    "assistant.local_model": ("qwen3-1.7b", _model, "assistant:configure", None),
    # Phones may connect from anywhere (link/hub.py). Off until an owner turns it on.
    "phones.away": (False, _bool, "system:admin", None),
    "phones.public_url": ("", _public_url, "system:admin", None),
    "developer.ai_changes": (False, _bool, "users:admin", None),
    # Live Home (modules/live.py): the watch, a day of movement for the replay, where the radar is
    "live.mode": ("home", _choice("home", "night", "away"), "home:locks", None),
    "live.light": ("sun", _choice("sun", "day", "lights"), "home:control", None),     # how the 3D house is lit: by the sun, always as by day, or dark with lit rooms
    "live.spots": (False, _bool, "home:admin", None),          # show good places for radar modules in the house
    "live.history": (True, _bool, "home:admin", None),
    "live.radar_address": ("", _radar_address, "home:admin", None),
}


class Settings:
    def __init__(self, core: Core):
        self.core = core
        core.storage.migrate("system", MIGRATIONS)
        # tell the session what the screen should be (it may have restarted since)
        self.display().request(self.get("display.resolution"), self.get("display.scale"), None, self.get("display.rotation"))
        self._tell_osk()

    def get(self, key: str) -> Any:
        if key not in SETTINGS:
            raise KeyError(key)
        row = self.core.storage.one("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(row["value"]) if row else SETTINGS[key][0]

    def all(self) -> dict[str, Any]:
        return {k: self.get(k) for k in SETTINGS}

    def set(self, key: str, value: Any, who: Principal) -> dict:
        if key not in SETTINGS:
            raise KeyError(key)
        _, validate, scope, action = SETTINGS[key]
        if not who.can(scope):
            raise PermissionError(f"Changing {key} needs the '{scope}' permission")
        value = validate(value)
        old = self.get(key)
        hw = None
        if action is not None:
            hw = action(value).as_dict()
            if hw["available"] and not hw["ok"]:
                raise RuntimeError(hw.get("reason") or f"The system refused to change {key}")
        self.store(key, value)
        out = {"key": key, "value": value, "hardware": hw}
        if key in ("display.resolution", "display.scale", "display.rotation") and value != old:
            prev = {k: self.get("display." + k) for k in ("resolution", "scale", "rotation")}
            prev[key.split(".")[1]] = old
            token = self.display().request(self.get("display.resolution"), self.get("display.scale"), prev, self.get("display.rotation"))
            if token:
                out["confirm"] = {"token": token, "seconds": display.CONFIRM_SECONDS}
        return out

    def store(self, key: str, value: Any) -> None:
        """Save a setting that has already been checked, and tell every screen."""
        self.core.storage.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=datetime('now')",
            (key, json.dumps(value)),
        )
        if key == "input.onscreen_keyboard":
            self._tell_osk()
        if key in ("appearance.wallpaper", "appearance.wallpaper_night", "appearance.sleep_wallpaper") and "wallpapers" in self.core.modules and value not in ("", "black", "same"):
            self.core.modules["wallpapers"].used(value)
        self.core.bus.publish("system.setting.changed", {"key": key, "value": value})

    def _tell_osk(self) -> None:
        """For the session agent, which runs the keyboard for Chrome and other apps (cloak/osk.py)."""
        try:
            session_dir().mkdir(parents=True, exist_ok=True)
            (session_dir() / "osk").write_text(self.get("input.onscreen_keyboard") + "\n")
        except OSError as e:
            log.warning("on-screen keyboard setting: %s", e)

    def display(self) -> display.DisplayControl:
        return display.DisplayControl(session_dir())

    def display_state(self) -> dict:
        """The screens, what Auto would pick, and any change waiting to be confirmed.
        Also notices a change the session undid because nobody confirmed it."""
        ctl = self.display()
        for f in ctl.dir.glob("reverted-*") if ctl.dir.exists() else []:
            try:
                prev = json.loads(f.read_text())
                for k in ("resolution", "scale", "rotation"):
                    if k not in prev:
                        continue
                    self.core.storage.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                                              (f"display.{k}", json.dumps(prev[k])))
                f.unlink()
                ctl.request(prev["resolution"], prev["scale"], None, prev.get("rotation", "landscape"))
                self.core.bus.publish("system.display.reverted", prev)
            except (OSError, ValueError, KeyError):
                pass
        outs = ctl.outputs()
        main = display.primary(outs)
        res, scale, rot = self.get("display.resolution"), self.get("display.scale"), self.get("display.rotation")
        auto = display.resolve(outs, "auto", "auto", rot)
        modes = sorted({(m["width"], m["height"]): m for m in main["modes"]}.values(),
                       key=lambda m: -m["width"] * m["height"]) if main else []
        return {"screen": main and {"name": main["name"], "description": main["description"], "mm": main["mm"],
                                    "inches": round(display.diagonal_inches(main), 1) if display.diagonal_inches(main) else None},
                "resolution": res, "scale": scale, "rotation": rot, "text_size": self.get("display.text_size"),
                "effective": display.resolve(outs, res, scale, rot), "auto": auto, "rotations": list(display.ROTATIONS),
                "resolutions": [f"{m['width']}x{m['height']}" for m in modes], "scales": list(display.SCALES),
                "pending": ctl.pending(), "detected": bool(main)}


# ---------------------------------------------------------------------------
# Session mode (CLOAK HOME / CLOAK DESKTOP). The session launcher
# (os/overlay/usr/lib/cloak/cloak-session) reads this file each time a compositor
# exits and starts the matching one.
# ---------------------------------------------------------------------------
def session_dir() -> Path:
    return Path(os.environ.get("CLOAK_SESSION_DIR", "/run/cloak/session"))


log = logging.getLogger("cloak.system")
router = APIRouter(prefix="/system", tags=["system"])


def settings(core: Core = Depends(get_core)) -> Settings:
    return core.modules["settings"]


class SettingIn(BaseModel):
    value: Any


class WifiIn(BaseModel):
    ssid: str
    password: str | None = None


class ModeIn(BaseModel):
    mode: str
    open_app: str | None = None


@router.get("/settings")
def get_settings(_: Principal = Depends(require("system:read")), s: Settings = Depends(settings)):
    return s.all()


@router.put("/settings/{key}")
def put_setting(key: str, body: SettingIn, p: Principal = Depends(require("system:read")),
                s: Settings = Depends(settings)):
    try:
        return s.set(key, body.value, p)
    except KeyError as e:
        raise HTTPException(404, f"Unknown setting {key}") from e
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, f"{key} {e}") from e
    except RuntimeError as e:
        raise HTTPException(502, str(e)) from e


class ConfirmIn(BaseModel):
    token: str


@router.get("/input")
def get_input():
    """Connected keyboards, mice, touchpads and touchscreens. Public: the sign-in and
    welcome screens need it too, and it says nothing about the household."""
    return inputdev.detect()


@router.get("/display")
def get_display(_: Principal = Depends(require("system:read")), s: Settings = Depends(settings)):
    return s.display_state()


@router.post("/display/confirm")
def confirm_display(body: ConfirmIn, _: Principal = Depends(require("system:read")), s: Settings = Depends(settings)):
    if not s.display().confirm(body.token):
        raise HTTPException(409, "That change was already undone")
    return {"ok": True}


@router.post("/display/revert")
def revert_display(body: ConfirmIn, _: Principal = Depends(require("system:read")), s: Settings = Depends(settings)):
    if not s.display().revert_now(body.token):
        raise HTTPException(409, "That change was already undone")
    return {"ok": True}


@router.get("/timezones")
def timezones(_: Principal = Depends(require("system:read"))):
    return hal.list_timezones()


@router.get("/status")
def status(_: Principal = Depends(require("system:read")), core: Core = Depends(get_core)):
    return {
        "version": "0.1.0-dev",
        "network": hal.network_status().as_dict(),
        "volume": hal.get_volume().as_dict(),
        "offline_mode": core.config.offline,
    }


@router.get("/network/wifi")
def wifi_list(_: Principal = Depends(require("system:read"))):
    return hal.wifi_scan().as_dict()


@router.post("/network/wifi")
def wifi_connect(body: WifiIn, _: Principal = Depends(require("system:admin"))):
    r = hal.wifi_connect(body.ssid, body.password)
    if r.available and not r.ok:
        raise HTTPException(502, r.reason or "Could not join that network")
    return r.as_dict()


@router.post("/session/mode")
def set_mode(body: ModeIn, _: Principal = Depends(require("apps:launch")), core: Core = Depends(get_core)):
    if body.mode not in ("home", "desktop"):
        raise HTTPException(422, "mode must be home or desktop")
    d = session_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
        (d / "mode").write_text(body.mode + "\n")
        open_app = d / "open-app"
        if body.open_app:
            open_app.write_text(body.open_app + "\n")
        elif open_app.exists():
            open_app.unlink()
    except OSError as e:
        raise HTTPException(503, f"Session control is not available here: {e.strerror}") from e
    core.bus.publish("session.mode.requested", {"mode": body.mode})
    return {"mode": body.mode}


class PowerIn(BaseModel):
    action: Literal["poweroff", "restart"]


@router.post("/power", status_code=202)
def power(body: PowerIn, p: Principal = Depends(require("system:basic")), core: Core = Depends(get_core)):
    """Turn the device off or restart it. cloak-power (root) does it; see cloak-power.path."""
    if (p.label or "").startswith("phone:"):
        raise HTTPException(403, "Do this on the CLOAK screen")
    f = session_dir() / "power"
    try:
        tmp = f.with_name(".power.tmp")
        tmp.write_text(body.action + "\n")
        tmp.replace(f)
    except OSError as e:
        raise HTTPException(503, "This device can't be turned off from here") from e
    core.bus.publish("system.power", {"action": body.action})
    return {"ok": True}


# ---------------------------------------------------------------------------
# Appearance presets and wallpapers
# ---------------------------------------------------------------------------
WALLPAPER_MAX_BYTES = 15 * 1024 * 1024
WALLPAPER_MAX_SIDE = 2560
IMPORT_ROOTS = ("/media", "/run/media", "/mnt")   # USB drives; see import_wallpaper


def wallpaper_dir(core: Core) -> Path:
    d = core.config.data_dir / "wallpapers"
    d.mkdir(parents=True, exist_ok=True)
    return d


def store_wallpaper(core: Core, data: bytes, most: int = WALLPAPER_MAX_BYTES) -> str:
    """Decode, shrink and re-encode an image. Returns its wallpaper id ("photo:<hash>").

    Re-encoding means only plain JPEG pixels are ever stored or shown: no metadata
    (location, camera), no oddly crafted files reaching the display stack.
    """
    import hashlib
    import io

    from PIL import Image, ImageOps, UnidentifiedImageError

    if len(data) > most:
        raise ValueError(f"That image is over {most // 1024 // 1024} MB")
    Image.MAX_IMAGE_PIXELS = 80_000_000
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        img = Image.open(io.BytesIO(data))
        img.draft("RGB", (WALLPAPER_MAX_SIDE, WALLPAPER_MAX_SIDE))      # large JPEGs: decode at a smaller size
        img = ImageOps.exif_transpose(img).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise ValueError("That file isn't an image CLOAK can use (try JPEG, PNG or WebP)") from e
    img.thumbnail((WALLPAPER_MAX_SIDE, WALLPAPER_MAX_SIDE))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=86, optimize=False)
    blob = out.getvalue()
    wid = hashlib.sha256(blob).hexdigest()[:16]
    (wallpaper_dir(core) / f"{wid}.jpg").write_bytes(blob)
    return f"photo:{wid}"


@router.get("/looks")
def get_looks(_: Principal = Depends(require("system:read"))):
    return looks.looks()


@router.post("/wallpapers", status_code=201)
async def upload_wallpaper(request: Request, _: Principal = Depends(require("system:basic")), core: Core = Depends(get_core)):
    """Raw image bytes in the body (the phone app and the shell's photo picker use this)."""
    body = await request.body()
    try:
        return {"id": store_wallpaper(core, body)}
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


class ImportIn(BaseModel):
    path: str


@router.post("/wallpapers/import", status_code=201)
def import_wallpaper(body: ImportIn, _: Principal = Depends(require("system:basic")), core: Core = Depends(get_core)):
    """Import a photo from a USB drive. Only paths under the removable-media folders are allowed."""
    p = Path(body.path).resolve()
    roots = [Path(r) for r in os.environ.get("CLOAK_IMPORT_ROOTS", ":".join(IMPORT_ROOTS)).split(":")]
    if not any(p.is_relative_to(r.resolve()) for r in roots):
        raise HTTPException(403, "Photos can only be imported from a USB drive")
    if not p.is_file():
        raise HTTPException(404, "File not found")
    try:
        return {"id": store_wallpaper(core, p.read_bytes()[: WALLPAPER_MAX_BYTES + 1])}
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.get("/wallpapers")
def list_wallpapers(_: Principal = Depends(require("system:read")), core: Core = Depends(get_core)):
    return [f"photo:{f.stem}" for f in sorted(wallpaper_dir(core).glob("*.jpg"), key=lambda f: f.stat().st_mtime, reverse=True)]


@router.get("/wallpapers/{wid}.jpg")
def get_wallpaper(wid: str, request: Request, token: str = "", core: Core = Depends(get_core)):
    """Served to the shell's Image element, which can't send headers: token in the query."""
    from fastapi.responses import FileResponse

    from ..common.auth import AuthError
    try:
        p = core.identity.resolve(token or request.headers.get("authorization", "").removeprefix("Bearer ").strip())
    except AuthError as e:
        raise HTTPException(401, "Not signed in") from e
    if not p.can("system:read") or not re.fullmatch(r"[0-9a-f]{16}", wid):
        raise HTTPException(404, "No such wallpaper")
    f = wallpaper_dir(core) / f"{wid}.jpg"
    if not f.is_file():
        raise HTTPException(404, "No such wallpaper")
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.delete("/wallpapers/{wid}")
def delete_wallpaper(wid: str, p: Principal = Depends(require("system:basic")), core: Core = Depends(get_core)):
    if not re.fullmatch(r"[0-9a-f]{16}", wid):
        raise HTTPException(404, "No such wallpaper")
    (wallpaper_dir(core) / f"{wid}.jpg").unlink(missing_ok=True)
    core.modules["wallpapers"].gone(f"photo:{wid}")
    s = core.modules["settings"]
    for key, plain in (("appearance.wallpaper", "none"), ("appearance.wallpaper_night", ""), ("appearance.sleep_wallpaper", "black")):
        if s.get(key) == f"photo:{wid}":
            s.set(key, plain, p)
    return {"ok": True}
