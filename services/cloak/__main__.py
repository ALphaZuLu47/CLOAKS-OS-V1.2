"""Run cloakd:  python -m cloak   (systemd: cloakd.service)

Two servers share one process: the full API for the CLOAK screen (127.0.0.1:8470)
and the phone app's server (127.0.0.1:8472), which carries only phone-safe routes and
is what a Cloudflare Tunnel or Tailscale publishes (see os/remote-access).
"""
import asyncio
import logging
import os

import uvicorn

from .app import create_app
from .common.config import Config
from .modules.phones import create_companion_app


async def serve() -> None:
    config = Config.from_env()
    app = create_app(config)
    phone_app = create_companion_app(app.state.core)
    main = uvicorn.Server(uvicorn.Config(app, host=config.host, port=config.port, log_level="info", access_log=False,
                                         timeout_graceful_shutdown=3))
    phone = uvicorn.Server(uvicorn.Config(phone_app, host=os.environ.get("CLOAK_PHONE_HOST", "127.0.0.1"),
                                          port=int(os.environ.get("CLOAK_PHONE_PORT", "8472")), log_level="warning",
                                          access_log=False, proxy_headers=True, lifespan="off", timeout_graceful_shutdown=3))
    await asyncio.gather(main.serve(), phone.serve())


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # request URLs include the home location
    asyncio.run(serve())


if __name__ == "__main__":
    main()
