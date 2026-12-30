"""/api/v1/apps: what the launcher shows.

CLOAK's own apps are listed first. Installed Linux desktop applications are read
from their .desktop files (Debian packages and Flatpak exports). Launching a
desktop app from CLOAK HOME switches the session to CLOAK DESKTOP and opens it
there (see docs/adr/0003).
"""
from __future__ import annotations

import configparser
import os
from pathlib import Path

from fastapi import APIRouter, Depends

from ..common.auth import Principal
from ..core import require
from . import store

BUILTIN = [
    {"id": "cloak.home", "name": "Home", "icon": "home", "kind": "cloak"},
    {"id": "cloak.live", "name": "Live Home", "icon": "radar", "kind": "cloak"},
    {"id": "cloak.media", "name": "Media", "icon": "music", "kind": "cloak"},
    {"id": "spotify", "name": "Spotify", "icon": "music", "kind": "web"},
    {"id": "apple-music", "name": "Apple Music", "icon": "music", "kind": "web"},
    {"id": "youtube", "name": "YouTube", "icon": "video", "kind": "web"},
    {"id": "cloak.podcasts", "name": "Podcasts", "icon": "mic", "kind": "cloak"},
    {"id": "chrome", "name": "Google Chrome", "icon": "globe", "kind": "web"},
    {"id": "cloak.calendar", "name": "Calendar", "icon": "calendar", "kind": "cloak"},
    {"id": "cloak.tasks", "name": "Tasks", "icon": "tasks", "kind": "cloak"},
    {"id": "cloak.notes", "name": "Notes", "icon": "notes", "kind": "cloak"},
    {"id": "cloak.timers", "name": "Timers", "icon": "timer", "kind": "cloak"},
    {"id": "cloak.weather", "name": "Weather", "icon": "weather", "kind": "cloak"},
    {"id": "cloak.assistant", "name": "Assistant", "icon": "assistant", "kind": "cloak"},
    {"id": "cloak.settings", "name": "Settings", "icon": "settings", "kind": "cloak"},
    {"id": "cloak.desktop", "name": "Desktop", "icon": "desktop", "kind": "cloak"},
]
HOME_ASSISTANT = {"id": "home-assistant", "name": "Home Assistant", "icon": "home", "kind": "web", "official_icon": True}
# Third-party apps CLOAK opens (see media.py). They keep their own official icons: /apps/<id>/icon.
for _a in BUILTIN:
    _a["official_icon"] = _a["kind"] == "web"


def desktop_dirs() -> list[Path]:
    env = os.environ.get("CLOAK_APP_DIRS")
    if env:
        return [Path(p) for p in env.split(":")]
    return [Path("/usr/share/applications"), Path("/var/lib/flatpak/exports/share/applications"),
            Path("/usr/local/share/applications")]


def scan_desktop_apps() -> list[dict]:
    apps: dict[str, dict] = {}
    for d in desktop_dirs():
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.desktop")):
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                cp.read(f, encoding="utf-8")
                e = cp["Desktop Entry"]
            except (configparser.Error, KeyError, UnicodeDecodeError):
                continue
            if e.get("Type") != "Application" or e.getboolean("NoDisplay", fallback=False) \
                    or e.getboolean("Hidden", fallback=False) or not e.get("Exec"):
                continue
            if f.stem in ("google-chrome", "com.google.Chrome"):      # already listed as CLOAK's own Chrome entry
                continue
            if e.get("OnlyShowIn") or "CLOAK" in (e.get("NotShowIn") or ""):
                continue
            apps.setdefault(f.stem, {"id": f.stem, "name": e.get("Name", f.stem), "icon": e.get("Icon", ""),
                                     "kind": "desktop", "categories": [c for c in e.get("Categories", "").split(";") if c]})
    return sorted(apps.values(), key=lambda a: a["name"].lower())


router = APIRouter(prefix="/apps", tags=["apps"])


@router.get("")
def list_apps(_: Principal = Depends(require("apps:launch"))):
    added = [HOME_ASSISTANT] if store.installed("home-assistant") else []
    return {"cloak": [*BUILTIN[:1], *added, *BUILTIN[1:]], "desktop": scan_desktop_apps()}


# ---------------------------------------------------------------------------
# Official icons for apps CLOAK didn't make
#
# Like any OS, CLOAK shows other companies' apps with their own icons, taken
# from the app itself and never redrawn: an installed app's icon from its
# .desktop entry and icon theme (Chrome installs its own), and a web app's
# icon from the site's own web-app manifest or touch icon, which is what the
# site publishes for home screens. Fetched once and kept in the data folder.
# ---------------------------------------------------------------------------
import json as _json  # noqa: E402
import re as _re  # noqa: E402
from urllib.parse import urljoin  # noqa: E402

from fastapi import HTTPException, Request  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402

from ..core import Core, get_core  # noqa: E402

ICON_DIRS = [Path("/usr/share/icons/hicolor"), Path("/var/lib/flatpak/exports/share/icons/hicolor")]
SIZES = ["512x512", "256x256", "192x192", "128x128", "96x96", "64x64", "48x48", "scalable"]
INSTALLED_ICON = {"chrome": "google-chrome"}        # CLOAK id -> icon name the app installs
MAX_ICON_BYTES = 1_000_000


def theme_icon_path(name: str) -> Path | None:
    if not name:
        return None
    p = Path(name)
    if p.is_absolute():
        return p if p.is_file() else None
    if not _re.fullmatch(r"[\w.+-]+", name):
        return None
    for base in ICON_DIRS:
        for size in SIZES:
            for ext in ("png", "svg"):
                f = base / size / "apps" / f"{name}.{ext}"
                if f.is_file():
                    return f
    for ext in ("png", "svg", "xpm"):
        f = Path("/usr/share/pixmaps") / f"{name}.{ext}"
        if f.is_file():
            return f
    return None


def pick_page_icon(html: str, base_url: str) -> tuple[str | None, str | None]:
    """(manifest URL, best touch/link icon URL) from a page's <head>."""
    manifest = icon = None
    best = -1
    for tag in _re.findall(r"<link\b[^>]*>", html, _re.I):
        rel = (_re.search(r'rel=["\']([^"\']+)', tag, _re.I) or [None, ""])[1].lower()
        href = (_re.search(r'href=["\']([^"\']+)', tag, _re.I) or [None, ""])[1]
        if not href:
            continue
        if rel == "manifest":
            manifest = urljoin(base_url, href)
        elif "apple-touch-icon" in rel or rel in ("icon", "shortcut icon"):
            m = _re.search(r'sizes=["\'](\d+)x', tag, _re.I)
            score = int(m.group(1)) if m else (180 if "apple-touch-icon" in rel else 16)
            if href.endswith(".svg"):
                score = max(score, 256)
            if score > best:
                best, icon = score, urljoin(base_url, href)
    return manifest, icon


def pick_manifest_icon(manifest: dict, base_url: str) -> str | None:
    best, url = -1, None
    for i in manifest.get("icons", []) or []:
        if "monochrome" in str(i.get("purpose", "")):
            continue
        sizes = [int(s.split("x")[0]) for s in str(i.get("sizes", "")).split() if "x" in s and s.split("x")[0].isdigit()]
        score = max(sizes or [0])
        if score > best and i.get("src"):
            best, url = score, urljoin(base_url, i["src"])
    return url


async def fetch_web_icon(core: Core, page_url: str) -> tuple[bytes, str]:
    r = await core.http.get(page_url, follow_redirects=True)
    r.raise_for_status()
    manifest_url, icon_url = pick_page_icon(r.text[:400_000], str(r.url))
    if manifest_url:
        try:
            m = await core.http.get(manifest_url, follow_redirects=True)
            icon_url = pick_manifest_icon(_json.loads(m.text), str(m.url)) or icon_url
        except (ValueError, Exception):  # noqa: BLE001 - fall back to the touch icon
            pass
    if not icon_url:
        raise LookupError("no icon published")
    ic = await core.http.get(icon_url, follow_redirects=True)
    ic.raise_for_status()
    kind = ic.headers.get("content-type", "").split(";")[0]
    if not kind.startswith("image/") or len(ic.content) > MAX_ICON_BYTES:
        raise LookupError("icon isn't an image")
    return ic.content, kind


@router.get("/{app_id}/icon")
async def app_icon(app_id: str, request: Request, core: Core = Depends(get_core)):
    """The app's own icon. Public on purpose: the shell's <Image> can't send a token, and
    these are the apps' published icons. 404 means 'show the plain tile'."""
    from .media import WEB_APPS
    p = theme_icon_path(INSTALLED_ICON.get(app_id, ""))
    if p is None and app_id not in WEB_APPS:
        app = next((a for a in scan_desktop_apps() if a["id"] == app_id), None)
        p = theme_icon_path(app["icon"]) if app else None
    if p is not None:
        return FileResponse(p)
    if app_id not in WEB_APPS:
        raise HTTPException(404, "No icon")
    cache = core.config.data_dir / "icons"
    for ext in ("png", "svg", "ico", "webp", "jpg"):
        f = cache / f"{app_id}.{ext}"
        if f.is_file():
            return FileResponse(f)
    if core.config.offline:
        raise HTTPException(404, "No icon yet")
    try:
        data, kind = await fetch_web_icon(core, WEB_APPS[app_id]["url"])
    except Exception:  # noqa: BLE001 - network or page change: the shell shows a plain tile
        raise HTTPException(404, "No icon yet") from None
    ext = {"image/png": "png", "image/svg+xml": "svg", "image/x-icon": "ico", "image/vnd.microsoft.icon": "ico",
           "image/webp": "webp", "image/jpeg": "jpg"}.get(kind, "png")
    cache.mkdir(parents=True, exist_ok=True)
    (cache / f"{app_id}.{ext}").write_bytes(data)
    return FileResponse(cache / f"{app_id}.{ext}")
