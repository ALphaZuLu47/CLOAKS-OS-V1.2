"""Updates: find, download and check new CLOAK versions; ask the installer to apply them.

cloakd runs unprivileged, so it never installs anything itself. It downloads an update
into /var/lib/cloak/updates/incoming/, checks its signature, then writes request.json.
cloak-updater.path notices and starts cloak-updater.service as root, which checks the
signature again (it trusts nothing cloakd says) and installs it. See cloak/update_core.py.

Where updates come from (Settings › Updates):
* an update channel: an https address of a latest.json, e.g. your GitHub repository's
  releases, which GitHub Actions fills every time you push a change
* a file: an admin uploads a .cloakupdate (from your PC, or `cloak-release push`)

When to install (updates.mode): "ask" shows a notification and waits for a tap;
"night" installs between 3 and 5 am; "auto" installs as soon as it's found.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import logging
import os
import re
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile

from .. import update_core as uc
from ..core import Core, get_core, require
from ..version import VERSION

log = logging.getLogger("cloak.updates")
router = APIRouter(prefix="/system/updates", tags=["updates"])
CHECK_EVERY = 6 * 3600
MAX_BUNDLE = 300 * 1024 * 1024


def validate_channel(v):
    if v == "" or (isinstance(v, str) and re.match(r"^https://[^\s/]+\.[^\s/]+/\S*$", v) and len(v) < 500):
        return v
    raise ValueError("must be an https:// address, or empty")


def validate_mode(v):
    if v in ("ask", "night", "auto"):
        return v
    raise ValueError('must be "ask", "night" or "auto"')


class Updates:
    def __init__(self, core: Core):
        self.core = core
        self.state = Path(core.config.data_dir) / "updates"
        self.keys = Path(os.environ.get("CLOAK_UPDATE_KEYS", "/etc/cloak/update-keys"))
        self.base = Path(os.environ.get("CLOAK_INSTALL_BASE", "/opt/cloak"))
        self.available: dict | None = None
        self.checked_at: float | None = None
        self.check_error: str | None = None
        self.downloading: dict | None = None

    # -- state -------------------------------------------------------------
    def _read(self, name: str, default):
        try:
            return json.loads((self.state / name).read_text())
        except (OSError, ValueError):
            return default

    def installed(self) -> list[str]:
        rel = self.base / "releases"
        try:
            return sorted((p.name for p in rel.iterdir() if p.is_dir() and re.match(r"^\d+(\.\d+){1,3}$", p.name)), key=uc.parse_version)
        except OSError:
            return []

    def summary(self) -> dict:
        st = self._read("status.json", None)
        busy = bool(st and st.get("state") in ("verifying", "installing", "restarting", "checking")) or (self.state / "request.json").exists()
        older = [v for v in self.installed() if uc.newer(VERSION, v)]
        avail = self.available if self.available and uc.newer(self.available["version"], VERSION) else None
        s = self.core.modules["settings"]
        return {"current": VERSION, "available": avail, "checked_at": self.checked_at, "check_error": self.check_error,
                "status": st, "busy": busy, "downloading": self.downloading, "history": self._read("history.json", [])[:10],
                "can_rollback": bool(older), "rollback_to": older[-1] if older else None,
                "channel_url": s.get("updates.channel_url"), "mode": s.get("updates.mode"), "keys": len(uc.load_public_keys(self.keys))}

    # -- finding updates -------------------------------------------------------
    async def check(self) -> dict | None:
        url = self.core.modules["settings"].get("updates.channel_url")
        self.checked_at = time.time()
        if not url:
            self.check_error = None
            return None
        try:
            r = await self.core.http.get(url, timeout=20, follow_redirects=True)
            r.raise_for_status()
            e = r.json()
            uc.parse_version(e["version"])
            if not str(e.get("url", "")).startswith("https://") or not re.fullmatch(r"[0-9a-f]{64}", str(e.get("sha256", ""))):
                raise ValueError("the channel entry needs an https url and a sha256")
            self.available = {k: e.get(k) for k in ("version", "notes", "created", "url", "sha256", "size")}
            self.check_error = None
        except (httpx.HTTPError, ValueError, KeyError, uc.UpdateError) as e:
            self.check_error = f"Couldn't check for updates: {e}"
            return None
        return self.available if uc.newer(self.available["version"], VERSION) else None

    async def download(self, entry: dict) -> Path:
        inc = self.state / "incoming"
        inc.mkdir(parents=True, exist_ok=True)
        dest = inc / f"cloak-{entry['version']}{uc.BUNDLE_SUFFIX}"
        if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == entry["sha256"]:
            return dest
        tmp = dest.with_suffix(".part")
        h, n = hashlib.sha256(), 0
        self.downloading = {"version": entry["version"], "done": 0, "size": entry.get("size")}
        try:
            async with self.core.http.stream("GET", entry["url"], timeout=60, follow_redirects=True) as r:
                r.raise_for_status()
                with tmp.open("wb") as f:
                    async for chunk in r.aiter_bytes(1 << 16):
                        n += len(chunk)
                        if n > MAX_BUNDLE:
                            raise uc.UpdateError("the update is too big")
                        h.update(chunk)
                        f.write(chunk)
                        self.downloading["done"] = n
        finally:
            self.downloading = None
        if h.hexdigest() != entry["sha256"]:
            tmp.unlink(missing_ok=True)
            raise uc.UpdateError("the download didn't match the channel's checksum")
        os.replace(tmp, dest)
        return dest

    # -- installing --------------------------------------------------------
    def request(self, body: dict) -> None:
        self.state.mkdir(parents=True, exist_ok=True)
        tmp = self.state / "request.json.tmp"
        tmp.write_text(json.dumps(body))
        os.replace(tmp, self.state / "request.json")   # cloak-updater.path starts the installer

    def install_file(self, path: Path) -> dict:
        m, _ = uc.verify_bundle(path, self.keys)
        if not uc.newer(m["version"], VERSION):
            raise uc.UpdateError(f"{m['version']} isn't newer than this CLOAK ({VERSION})")
        self.request({"action": "install", "file": path.name, "version": m["version"]})
        self.core.bus.publish("system.update.started", {"version": m["version"]})
        return m

    async def install_available(self) -> dict:
        if not self.available or not uc.newer(self.available["version"], VERSION):
            raise uc.UpdateError("there's no newer version to install")
        path = await self.download(self.available)
        return self.install_file(path)

    # -- background ----------------------------------------------------------
    def announce_result(self) -> None:
        """After a restart, tell people how the last update went (once)."""
        st = self._read("status.json", None)
        if not st or st.get("announced") or st.get("state") not in ("done", "rolled_back", "failed"):
            return
        n = self.core.modules["notify"]
        if st["state"] == "done" and not st.get("rolled_back"):
            n.create("updates", f"CLOAK updated to {st.get('version')}", st.get("notes") or "")
        elif st["state"] == "rolled_back":
            n.create("updates", "Update didn't work, so CLOAK went back", f"{st.get('attempted')}: {st.get('message', '')}. Still on {st.get('version')}.", "high")
        elif st["state"] == "failed":
            n.create("updates", "Update couldn't be installed", st.get("message", ""), "high")
        st["announced"] = True
        try:
            (self.state / "status.json").write_text(json.dumps(st))
        except OSError:
            pass

    async def run(self) -> None:
        self.announce_result()
        told: str | None = None
        await asyncio.sleep(60)
        while True:
            try:
                new = await self.check()
                mode = self.core.modules["settings"].get("updates.mode")
                if new and not self.summary()["busy"]:
                    hour = dt.datetime.now().hour
                    if mode == "auto" or (mode == "night" and 3 <= hour < 5):
                        await self.install_available()
                    elif told != new["version"]:
                        told = new["version"]
                        self.core.modules["notify"].create("updates", f"CLOAK {new['version']} is ready",
                                                           (new.get("notes") or "") + "\nInstall it in Settings › Updates.")
            except Exception as e:   # never let the update loop take cloakd down
                log.warning("update check: %s", e)
            await asyncio.sleep(CHECK_EVERY if self.core.modules["settings"].get("updates.mode") != "night" else 1800)


def _upd(core: Core = Depends(get_core)) -> Updates:
    return core.modules["updates"]


def _fail(e: Exception):
    raise HTTPException(422, str(e))


@router.get("")
def status(_=Depends(require("system:read")), u: Updates = Depends(_upd)):
    return u.summary()


@router.post("/check")
async def check(_=Depends(require("system:admin")), u: Updates = Depends(_upd)):
    await u.check()
    return u.summary()


@router.post("/install", status_code=202)
async def install(_=Depends(require("system:admin")), u: Updates = Depends(_upd)):
    if u.summary()["busy"]:
        raise HTTPException(409, "An update is already being installed")
    try:
        m = await u.install_available()
    except (uc.UpdateError, httpx.HTTPError) as e:
        _fail(e)
    return {"version": m["version"], "notes": m["notes"], "message": "Installing. CLOAK restarts in a moment."}


@router.post("/upload", status_code=202)
async def upload(file: UploadFile, install: bool = True, _=Depends(require("system:admin")), u: Updates = Depends(_upd)):
    """Install a .cloakupdate sent from your PC (tools/cloak-release.py push)."""
    if u.summary()["busy"]:
        raise HTTPException(409, "An update is already being installed")
    inc = u.state / "incoming"
    inc.mkdir(parents=True, exist_ok=True)
    tmp = inc / "upload.part"
    n = 0
    with tmp.open("wb") as f:
        while chunk := await file.read(1 << 16):
            n += len(chunk)
            if n > MAX_BUNDLE:
                tmp.unlink(missing_ok=True)
                raise HTTPException(413, "That file is too big to be a CLOAK update")
            f.write(chunk)
    try:
        m, _ = uc.verify_bundle(tmp, u.keys)
        dest = inc / f"cloak-{m['version']}{uc.BUNDLE_SUFFIX}"
        os.replace(tmp, dest)
        if install:
            u.install_file(dest)
    except uc.UpdateError as e:
        tmp.unlink(missing_ok=True)
        _fail(e)
    return {"version": m["version"], "notes": m["notes"], "installing": install}


@router.post("/rollback", status_code=202)
def rollback(_=Depends(require("system:admin")), u: Updates = Depends(_upd)):
    s = u.summary()
    if s["busy"]:
        raise HTTPException(409, "An update is already being installed")
    if not s["can_rollback"]:
        raise HTTPException(409, "There's no earlier version on this device")
    u.request({"action": "rollback"})
    return {"version": s["rollback_to"]}
