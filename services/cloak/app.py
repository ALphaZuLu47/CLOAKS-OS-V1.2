"""cloakd: the CLOAK core daemon. Builds the FastAPI app and wires the modules."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .common.auth import AuthError
from .common.config import Config
from .core import Core
from .link.hub import Link
from .modules import apps, assistant, developer, home, identity, installer, live, media, notify, peripherals, phones, pim, store, system, updates, wallpapers, weather
from .version import VERSION

API = "/api/v1"
log = logging.getLogger("cloakd")


def create_app(config: Config, transport: httpx.AsyncBaseTransport | None = None,
               start_background: bool = True) -> FastAPI:
    core = Core.create(config, transport)
    core.modules["pim"] = pim.Pim(core.storage, core.bus)
    core.modules["settings"] = system.Settings(core)
    core.modules["weather"] = weather.Weather(core)
    core.modules["notify"] = notify.Notifications(core)
    core.modules["assistant"] = assistant.Assistant(core)
    core.modules["developer"] = developer.Developer(core)
    core.modules["media"] = media.Media(core)
    core.modules["home"] = home.Home(core, adapters=None if start_background else [])
    core.modules["phones"] = phones.Phones(core)
    core.modules["live"] = live.Live(core)
    core.modules["wallpapers"] = wallpapers.Walls(core)
    core.modules["link"] = Link(core)
    core.modules["updates"] = updates.Updates(core)
    core.modules["store"] = store.Store(core)
    core.modules["install"] = installer.Install(core)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        tasks = []
        if start_background:
            tasks = [asyncio.create_task(core.modules["pim"].run_scheduler(), name="timers"),
                     asyncio.create_task(core.modules["notify"].run(), name="notify")]
            await core.modules["home"].start()
            tasks.append(asyncio.create_task(core.modules["phones"].run(), name="phones"))
            tasks.append(asyncio.create_task(core.modules["live"].run(), name="live"))
            tasks.append(asyncio.create_task(core.modules["wallpapers"].run(), name="wallpapers"))
            tasks.append(asyncio.create_task(core.modules["link"].run(), name="link"))
            tasks.append(asyncio.create_task(core.modules["updates"].run(), name="updates"))
            tasks.append(asyncio.create_task(core.modules["install"].watch(), name="install"))
            tasks.append(asyncio.create_task(core.modules["store"].run(), name="store"))
            tasks.append(asyncio.create_task(core.modules["assistant"].run(), name="assistant"))
        log.info("cloakd ready on %s:%s, data in %s", config.host, config.port, config.data_dir)
        yield
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await core.modules["home"].stop()
        await core.http.aclose()
        core.storage.close()

    app = FastAPI(title="CLOAK OS API", version=VERSION, lifespan=lifespan,
                  docs_url=f"{API}/docs", openapi_url=f"{API}/openapi.json", redoc_url=None)
    app.state.core = core
    # The QML shell loads from file:// (Origin "null"); nothing else on the device needs CORS.
    app.add_middleware(CORSMiddleware, allow_origins=["null"], allow_methods=["*"],
                       allow_headers=["Authorization", "Content-Type"])

    for r in (identity.router, pim.router, system.router, weather.router, notify.router,
              assistant.router, store.router, apps.router, developer.router, media.router, home.router, phones.router,
              updates.router, installer.router, live.router, wallpapers.router, peripherals.router):
        app.include_router(r, prefix=API)
    core.modules["developer"].attach(app)   # installed extension backends under /api/v1/ext/<id>

    live.attach(app, core)                  # the 3D overview's page at /live/

    @app.get(f"{API}/health", tags=["system"])
    def health():
        return {"ok": True, "version": VERSION}

    @app.websocket(f"{API}/events")
    async def events(ws: WebSocket, token: str = ""):
        # Browsers and QML cannot set headers on a WebSocket, so the token comes as a
        # query parameter. The socket is bound to localhost only (see SECURITY.md).
        try:
            core.identity.resolve(token)
        except AuthError:
            await ws.close(code=4401)
            return
        await ws.accept()
        q = core.bus.subscribe("*")
        try:
            while True:
                ev = await q.get()
                await ws.send_text(ev.to_json())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            core.bus.unsubscribe(q)

    return app
