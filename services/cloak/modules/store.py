"""/api/v1/apps/store: extra apps CLOAK can install (Apps › Get more apps).

cloakd runs unprivileged, so it only asks: it writes a request naming one of the apps
below, and cloak-store (root, os/overlay/usr/lib/cloak/cloak-store) installs it from a
fixed list of its own. Progress comes back through /var/lib/cloak/store/status.json.

Google Chrome is asked for automatically the first time CLOAK is online, because Spotify
and Apple Music can't play without it and its licence doesn't let the image include it.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from ..common.auth import Principal
from ..core import Core, get_core, require
from ..osk import svg_icons

log = logging.getLogger("cloak.store")
HELPER = Path("/usr/lib/cloak/cloak-store")
HA_MARK = Path(os.environ.get("CLOAK_HA_MARK", "/etc/cloak/homeassistant.installed"))
AI_MODEL = Path("/usr/lib/cloak-llm/llama-server")
AUTO_TRIES = 4

CATALOG = [
    {"id": "chrome", "name": "Google Chrome", "size": "400 MB", "open": "chrome", "can_remove": False,
     "about": "The full browser. Spotify and Apple Music need it to play."},
    {"id": "home-assistant", "name": "Home Assistant", "size": "2 GB", "open": "home-assistant", "can_remove": True,
     "about": "The open smart-home system, running on this device. You make its account the first time you open it."},
    {"id": "local-ai", "name": "On-device AI", "size": "2 GB, about 20 minutes", "open": "", "can_remove": True,
     "about": "A private assistant that runs on this device and needs no internet. Use it alone or together with Claude."},
]
IDS = {a["id"] for a in CATALOG}


def installed(app: str) -> bool:
    if app == "chrome":
        return any(shutil.which(b) for b in ("google-chrome-stable", "google-chrome"))
    if app == "home-assistant":
        return HA_MARK.is_file()
    if app == "local-ai":
        return AI_MODEL.is_file()
    return False


class Store:
    def __init__(self, core: Core):
        self.core = core
        self.dir = Path(core.config.data_dir) / "store"

    def _status(self) -> dict:
        try:
            d = json.loads((self.dir / "status.json").read_text())
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _queued(self) -> set[str]:
        try:
            return {f.stem for f in (self.dir / "requests").iterdir()}
        except OSError:
            return set()

    def list(self) -> list[dict]:
        st, queued, out = self._status(), self._queued(), []
        for a in CATALOG:
            s = st.get(a["id"]) or {}
            have = installed(a["id"])
            state = ("waiting" if a["id"] in queued else
                     s["state"] if s.get("state") in ("installing", "removing") else
                     "installed" if have else "failed" if s.get("state") == "failed" else "available")
            msg = s.get("message", "") if state in ("installing", "removing", "failed") else ""
            out.append({**a, "state": state, "message": msg})
        return out

    def request(self, app: str, action: str) -> None:
        if app not in IDS or action not in ("install", "remove"):
            raise LookupError("No such app")
        cur = next(a for a in self.list() if a["id"] == app)
        if cur["state"] in ("waiting", "installing", "removing"):
            raise ValueError(f"{cur['name']} is already being {'removed' if cur['state'] == 'removing' else 'installed'}")
        if action == "remove" and not cur["can_remove"]:
            raise ValueError(f"{cur['name']} can't be removed: other apps need it")
        self._ask(app, action)
        self.core.bus.publish("apps.changed", {"id": app})

    def _ask(self, app: str, action: str) -> None:
        q = self.dir / "requests"
        q.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / f".{app}.tmp"
        tmp.write_text(json.dumps({"app": app, "action": action}))
        os.replace(tmp, q / f"{app}.json")          # cloak-store.path starts the installer

    # -- background ----------------------------------------------------------
    def clear_interrupted(self) -> None:
        """The power went off halfway through: say so instead of 'installing' for ever."""
        st = self._status()
        stuck = [k for k, v in st.items() if isinstance(v, dict) and v.get("state") in ("installing", "removing")]
        if not stuck:
            return
        r = subprocess.run(["systemctl", "is-active", "cloak-store.service"], capture_output=True, text=True)
        if r.stdout.strip() in ("active", "activating"):
            return
        for k in stuck:
            st[k] = {"state": "failed", "message": "It was interrupted. Try again.", "at": int(time.time())}
        tmp = self.dir / ".status.tmp"
        tmp.write_text(json.dumps(st))
        os.replace(tmp, self.dir / "status.json")

    def announce(self, before: dict, now: dict) -> None:
        n = self.core.modules["notify"]
        for a in CATALOG:
            old, new = before.get(a["id"], {}), now.get(a["id"], {})
            if new == old:
                continue
            self.core.bus.publish("apps.changed", {"id": a["id"]})
            if new.get("state") == old.get("state"):
                continue
            if new.get("state") == "installed":
                n.create("apps", f"{a['name']} is ready", "Turn it on in Settings › Assistant." if a["id"] == "local-ai" else
                         "Open it from Apps, or add its widget to your home screen.")
            elif new.get("state") == "failed":
                n.create("apps", f"{a['name']} couldn't be installed", new.get("message", ""))

    async def run(self) -> None:
        if not HELPER.exists():           # a development computer, not a CLOAK device
            return
        await asyncio.sleep(15)
        try:
            self.clear_interrupted()
        except OSError as e:
            log.warning("store: %s", e)
        seen, tries, wait, tools, asked = self._status(), 0, 0.0, 0.0, 0
        while True:
            try:
                now = self._status()
                self.announce(seen, now)
                seen = now
                if (not (shutil.which("wl-copy") and svg_icons()) and asked < 4 and time.monotonic() >= tools and not self.core.config.offline
                        and "tools" not in self._queued()):
                    tools = time.monotonic() + 900
                    r = await self.core.http.get("https://deb.debian.org/debian/dists/trixie/Release", timeout=15)
                    if r.status_code == 200:
                        asked += 1
                        self._ask("tools", "install")
                if (tries < AUTO_TRIES and time.monotonic() >= wait and not self.core.config.offline
                        and self.core.identity.has_users() and not installed("chrome")
                        and next(a for a in self.list() if a["id"] == "chrome")["state"] in ("available", "failed")):
                    wait = time.monotonic() + 600
                    r = await self.core.http.get("https://dl.google.com/linux/linux_signing_key.pub", timeout=15)
                    if r.status_code == 200:            # online, and Google's download server answers
                        tries += 1
                        self.request("chrome", "install")
                        self.core.modules["notify"].create("apps", "Installing Google Chrome",
                                                           "This happens once and takes a few minutes. You can keep using CLOAK.")
            except Exception as e:  # noqa: BLE001 - keep watching whatever happens
                log.warning("store: %s", e)
            await asyncio.sleep(3)


router = APIRouter(prefix="/apps/store", tags=["apps"])


@router.get("")
def list_store(_: Principal = Depends(require("apps:launch")), core: Core = Depends(get_core)):
    return core.modules["store"].list()


@router.post("/{app}/{action}", status_code=202)
def act(app: str, action: str, _: Principal = Depends(require("system:admin")), core: Core = Depends(get_core)):
    try:
        core.modules["store"].request(app, action)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    return {"ok": True}
