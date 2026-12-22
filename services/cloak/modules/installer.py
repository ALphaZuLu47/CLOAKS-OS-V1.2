"""Settings › Install on this PC: offered while CLOAK runs from its USB stick.

cloakd only lists disks (lsblk needs no privileges) and writes a request;
cloak-installer.service (root) checks everything again and installs.
See cloak/installer_core.py.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import installer_core as ic
from ..core import Core, get_core, require

router = APIRouter(prefix="/system/install", tags=["install"])


class Install:
    def __init__(self, core: Core):
        self.core = core
        self.state = Path(core.config.data_dir) / "install"
        self.run = ic.run_cmd

    def status(self) -> dict | None:
        try:
            return json.loads((self.state / "status.json").read_text())
        except (OSError, ValueError):
            return None

    def busy(self) -> bool:
        st = self.status()
        return (self.state / "request.json").exists() or bool(st and st.get("state") in ("erasing", "copying", "finishing", "boot"))

    def summary(self) -> dict:
        live = ic.is_live(self.run)
        return {"live": live, "disks": ic.list_disks(self.run) if live else [], "status": self.status(), "busy": self.busy()}

    async def watch(self) -> None:
        """While running from the USB stick, point people to the installer (once per boot)."""
        import asyncio
        await asyncio.sleep(20)
        if ic.is_live(self.run) and not (self.status() or {}).get("state") == "done":
            self.core.modules["notify"].create("install", "CLOAK is running from the USB stick",
                                               "To keep it on this PC, go to Settings › Install on this PC.")

    def request(self, body: dict) -> None:
        self.state.mkdir(parents=True, exist_ok=True)
        tmp = self.state / "request.json.tmp"
        tmp.write_text(json.dumps(body))
        os.replace(tmp, self.state / "request.json")   # cloak-installer.path starts the installer


class InstallIn(BaseModel):
    disk: str
    size: int          # the size the person saw and confirmed; a different disk is refused


def _inst(core: Core = Depends(get_core)) -> Install:
    return core.modules["install"]


@router.get("")
def get_install(_=Depends(require("system:read")), i: Install = Depends(_inst)):
    return i.summary()


@router.post("", status_code=202)
def start_install(body: InstallIn, _=Depends(require("system:admin")), i: Install = Depends(_inst)):
    if not ic.is_live(i.run):
        raise HTTPException(409, "CLOAK is already installed on this PC")
    if i.busy():
        raise HTTPException(409, "Already installing")
    d = next((d for d in ic.list_disks(i.run) if d["path"] == body.disk), None)
    if not d:
        raise HTTPException(422, "That disk isn't connected")
    if not d["can_install"]:
        raise HTTPException(422, d["why_not"])
    if d["size"] != body.size:
        raise HTTPException(422, "The disk doesn't match the one you confirmed")
    i.request({"action": "install", "disk": d["path"], "size": d["size"]})
    i.core.bus.publish("system.install.started", {"disk": d["path"], "model": d["model"]})
    return {"disk": d["path"], "model": d["model"]}


@router.post("/restart", status_code=202)
def restart(_=Depends(require("system:admin")), i: Install = Depends(_inst)):
    st = i.status()
    if not st or st.get("state") != "done":
        raise HTTPException(409, "Restart once CLOAK is installed")
    i.request({"action": "restart"})
    return {"ok": True}
