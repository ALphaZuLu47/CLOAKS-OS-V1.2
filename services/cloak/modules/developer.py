"""/api/v1/developer: the assistant builds features as extensions; the owner approves.

Flow
1. The owner turns on Settings › Developer › "Let the assistant build features".
2. The owner asks, on screen or by talking to the assistant ("add a widget that counts
   down to our holiday"). The household's chosen AI (on-device or Claude) writes an
   extension. CLOAK checks it; if checks fail, the AI gets the problems back and one
   more try.
3. The proposal waits in Settings › Developer. Nothing runs yet.
4. The owner reads it and enters their PIN. CLOAK installs it, mounts its backend and
   tells the shell to load its widgets. No reboot. The previous version is kept, and
   "Roll back" restores it at once.
"""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from ..common.auth import AuthError, Principal
from ..core import Core, get_core, principal, require
from ..extensions import SDK_GUIDE, ExtensionError, ExtensionManager, load_backend
from ..sdk import KV, MIGRATIONS as KV_MIGRATIONS
from .assistant import ProviderError, Tool

log = logging.getLogger("cloakd.developer")
EXT_PREFIX = "/api/v1/ext"
MAX_ATTEMPTS = 2

SUBMIT = Tool(
    name="submit_extension",
    description="Submit the complete extension: every file, including manifest.json.",
    schema={"type": "object", "required": ["files", "summary"], "properties": {
        "summary": {"type": "string", "description": "One or two plain sentences on what it does, for the owner."},
        "files": {"type": "object", "additionalProperties": {"type": "string"},
                  "description": "File name -> full file contents"}}},
    scope="system:admin", handler=None,  # type: ignore[arg-type]
)


class Developer:
    def __init__(self, core: Core):
        self.core = core
        self.manager = ExtensionManager(core.config.data_dir)
        core.storage.migrate("sdk", KV_MIGRATIONS)
        self.app: FastAPI | None = None
        self.mounted: dict[str, str] = {}   # ext id -> live version

    def enabled(self) -> bool:
        return bool(self.core.modules["settings"].get("developer.ai_changes"))

    # ---- generating -------------------------------------------------------
    async def generate(self, p: Principal, request: str, extension_id: str | None = None) -> dict:
        if not self.enabled():
            raise ExtensionError("Building features is turned off. The owner can turn it on in Settings › Developer.")
        provider = self.core.modules["assistant"].provider()
        if provider is None:
            raise ExtensionError("Choose an AI in Settings › Assistant first (on this device or Claude).")
        prompt = f"The owner asked for: {request}"
        if extension_id:
            current = next((e for e in self.manager.live() if e["id"] == extension_id), None)
            if not current:
                raise ExtensionError("That extension isn't installed")
            files = {f.name: f.read_text() for f in current["dir"].iterdir() if f.is_file()}
            prompt += (f"\n\nThis is an UPDATE to the installed extension '{extension_id}' version "
                       f"{current['version']}. Keep its id, raise the version number, and return every file. "
                       f"Current files:\n{json.dumps(files, indent=1)}")
        conv = provider.begin(SDK_GUIDE, [], prompt)
        last = None
        for attempt in range(MAX_ATTEMPTS):
            try:
                text, calls = await provider.complete(conv, [SUBMIT], max_tokens=16000)
            except ProviderError as e:
                raise ExtensionError(str(e)) from e
            call = next((c for c in calls if c.name == "submit_extension"), None)
            if call is None or call.error or not isinstance(call.args.get("files"), dict):
                raise ExtensionError("The AI didn't produce an extension. Try describing the feature differently"
                                     + (" or switch to Claude, which is much better at writing code." if provider.kind == "local" else "."))
            files = {str(k): str(v) for k, v in call.args["files"].items()}
            last = self.manager.propose(files, request, p.name, provider.kind)
            last["summary"] = str(call.args.get("summary", ""))[:500]
            self._save_summary(last)
            if last["ok"] or attempt == MAX_ATTEMPTS - 1:
                break
            # Give the model its problems back and let it fix them once.
            self.manager.discard(last["id"])
            provider.add_results(conv, [(call, {"error": "CLOAK's checks failed. Fix these and submit again: "
                                                + "; ".join(last["problems"][:10])})])
        self.core.bus.publish("developer.proposal.created", {"id": last["id"], "ok": last["ok"]})
        return last

    def _save_summary(self, meta: dict) -> None:
        path = self.manager.staging / meta["id"] / "proposal.json"
        stored = json.loads(path.read_text())
        stored["summary"] = meta.get("summary", "")
        path.write_text(json.dumps(stored, indent=2))

    # ---- mounting backends (hot swap, no restart) --------------------------
    def attach(self, app: FastAPI) -> None:
        """Mount every enabled extension backend. A backend that fails is disabled, not fatal.

        A marker file records which backends were being loaded; if cloakd died while
        loading them last time, those extensions are disabled before trying again.
        """
        self.app = app
        marker = self.manager.root / "loading.json"
        if marker.exists():
            for ext_id in json.loads(marker.read_text() or "[]"):
                log.error("extension %s crashed cloakd while loading; disabling it", ext_id)
                self.manager.set_enabled(ext_id, False)
                self.core.modules["notify"].create("developer", f"Extension {ext_id} was turned off",
                                                   "It stopped CLOAK from starting. Roll it back or remove it in Settings › Developer.", "high")
        live = [e for e in self.manager.live() if e["enabled"]]
        marker.write_text(json.dumps([e["id"] for e in live]))
        for e in live:
            self.mount(e)
        marker.unlink(missing_ok=True)

    def mount(self, e: dict) -> None:
        backend = e["manifest"].get("backend")
        sub = FastAPI(title=f"Extension {e['id']}", docs_url=None, redoc_url=None, openapi_url=None)
        sub.state.core = self.core
        if backend:
            try:
                module = load_backend(e["dir"] / backend, KV(self.core.storage, e["id"]))
                sub.include_router(module.router, dependencies=[Depends(principal)])
            except Exception as exc:  # noqa: BLE001 — an extension must never take cloakd down
                log.exception("extension %s failed to load", e["id"])
                self.manager.set_enabled(e["id"], False)
                self.core.modules["notify"].create("developer", f"Extension {e['manifest'].get('name', e['id'])} failed to start",
                                                   f"{type(exc).__name__}: {exc}"[:300], "high")
                return
        self._swap(e["id"], sub)
        self.mounted[e["id"]] = e["version"]

    def unmount(self, ext_id: str) -> None:
        gone = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        self._swap(ext_id, gone)  # every path now 404s
        self.mounted.pop(ext_id, None)

    def _swap(self, ext_id: str, sub: FastAPI) -> None:
        assert self.app is not None
        path = f"{EXT_PREFIX}/{ext_id}"
        for route in self.app.router.routes:
            if getattr(route, "path", None) == path:
                route.app = sub  # type: ignore[attr-defined]
                return
        self.app.mount(path, sub)

    def refresh(self, ext_id: str) -> None:
        e = next((x for x in self.manager.live() if x["id"] == ext_id and x["enabled"]), None)
        if e:
            self.mount(e)
        else:
            self.unmount(ext_id)
        self.core.bus.publish("extensions.changed", {"id": ext_id, "version": self.mounted.get(ext_id)})

    def listing(self) -> list[dict]:
        out = []
        for e in self.manager.live():
            m = e["manifest"]
            out.append({
                "id": e["id"], "name": m.get("name"), "description": m.get("description"), "version": e["version"],
                "enabled": e["enabled"], "previous": e["history"][-1] if e["history"] else None,
                "backend": bool(m.get("backend")),
                "widgets": [{"id": w["id"], "title": w["title"], "type": f"ext:{e['id']}:{w['id']}",
                             "qml_url": (e["dir"] / w["file"]).resolve().as_uri()} for w in m.get("widgets", [])],
            })
        return out


# ---------------------------------------------------------------------------
# HTTP routes
# ---------------------------------------------------------------------------
router = APIRouter(prefix="/developer", tags=["developer"])


class BuildIn(BaseModel):
    request: str = Field(min_length=5, max_length=2000)
    extension_id: str | None = None


class PinIn(BaseModel):
    pin: str


def dev(core: Core = Depends(get_core)) -> Developer:
    return core.modules["developer"]


def _confirm_pin(core: Core, p: Principal, pin: str) -> None:
    """Installing code is the most powerful thing CLOAK does: always re-check the owner's PIN."""
    try:
        core.identity.verify_pin(p.user_id, pin)
    except AuthError as e:
        raise HTTPException(403 if e.status == 401 else e.status, "Wrong PIN" if e.status == 401 else str(e)) from e


def _err(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except ExtensionError as e:
        raise HTTPException(409, str(e)) from e


@router.get("/status")
def status(_: Principal = Depends(require("system:read")), d: Developer = Depends(dev)):
    s = d.core.modules["settings"]
    return {"enabled": d.enabled(), "provider": s.get("assistant.provider"),
            "proposals": len(d.manager.proposals()), "extensions": len(d.manager.live())}


@router.post("/proposals", status_code=201)
async def build(body: BuildIn, p: Principal = Depends(require("system:admin")), d: Developer = Depends(dev)):
    try:
        return await d.generate(p, body.request, body.extension_id)
    except ExtensionError as e:
        raise HTTPException(409, str(e)) from e


@router.get("/proposals")
def proposals(_: Principal = Depends(require("system:admin")), d: Developer = Depends(dev)):
    return d.manager.proposals()


@router.get("/proposals/{pid}")
def proposal(pid: str, _: Principal = Depends(require("system:admin")), d: Developer = Depends(dev)):
    return _err(d.manager.proposal, pid)


@router.delete("/proposals/{pid}")
def discard(pid: str, _: Principal = Depends(require("system:admin")), d: Developer = Depends(dev)):
    _err(d.manager.discard, pid)
    return {"ok": True}


@router.post("/proposals/{pid}/install")
def install(pid: str, body: PinIn, p: Principal = Depends(require("users:admin")), d: Developer = Depends(dev)):
    if not d.enabled():
        raise HTTPException(409, "Building features is turned off in Settings › Developer.")
    _confirm_pin(d.core, p, body.pin)
    result = _err(d.manager.install, pid)
    d.refresh(result["id"])
    return result


@router.get("/extensions")
def extensions(_: Principal = Depends(require("system:read")), d: Developer = Depends(dev)):
    return d.listing()


@router.post("/extensions/{ext_id}/rollback")
def rollback(ext_id: str, body: PinIn, p: Principal = Depends(require("users:admin")), d: Developer = Depends(dev)):
    _confirm_pin(d.core, p, body.pin)
    result = _err(d.manager.rollback, ext_id)
    d.refresh(ext_id)
    return result


@router.post("/extensions/{ext_id}/enable")
def enable(ext_id: str, body: PinIn, p: Principal = Depends(require("users:admin")), d: Developer = Depends(dev)):
    _confirm_pin(d.core, p, body.pin)
    _err(d.manager.set_enabled, ext_id, True)
    d.refresh(ext_id)
    return {"ok": True}


@router.post("/extensions/{ext_id}/disable")
def disable(ext_id: str, _: Principal = Depends(require("users:admin")), d: Developer = Depends(dev)):
    # Turning something off is always safe, so no PIN.
    _err(d.manager.set_enabled, ext_id, False)
    d.refresh(ext_id)
    return {"ok": True}


@router.post("/extensions/{ext_id}/remove")
def remove(ext_id: str, body: PinIn, p: Principal = Depends(require("users:admin")), d: Developer = Depends(dev)):
    _confirm_pin(d.core, p, body.pin)
    _err(d.manager.remove, ext_id)
    d.refresh(ext_id)
    return {"ok": True}


@router.post("/restart-shell")
def restart_shell(_: Principal = Depends(require("system:basic")), core: Core = Depends(get_core)):
    """Ask the touchscreen shell to restart (the session launcher brings it straight back)."""
    core.bus.publish("session.restart", {})
    return {"ok": True}
