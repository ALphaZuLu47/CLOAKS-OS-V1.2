"""The interface every protocol adapter implements."""
from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ...modules.home import Home

log = logging.getLogger("cloak.home")


class AdapterError(Exception):
    pass


class Adapter:
    protocol = "base"
    label = "Base"
    # How a new device is added: "permit" (open the network for a while, then
    # press the device's pairing button), "code" (type or scan a setup code),
    # "scan" (search nearby and pick one), or "auto" (found on its own).
    pair_kind = "auto"
    retry_seconds = 15
    # Shown when the radio service can't be reached, instead of a raw socket error.
    service_hint = ""

    def __init__(self, hub: "Home"):
        self.hub = hub
        self.state = "stopped"      # stopped | connecting | connected | not_running | unavailable
        self.detail = ""
        self._task: asyncio.Task | None = None

    # -- lifecycle -------------------------------------------------------------
    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._supervise(), name=f"home-{self.protocol}")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        self.state = "stopped"

    async def _supervise(self) -> None:
        """Keep the connection to the radio service up; mark devices offline while it's down."""
        while True:
            try:
                self.state = "connecting"
                await self.run()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 - any failure means "try again later"
                self.state = "not_running"
                self.detail = self.service_hint if isinstance(e, OSError) and self.service_hint else (str(e) or type(e).__name__)
                log.info("%s: %s; retrying in %ss", self.label, self.detail, self.retry_seconds)
            self.hub.mark_protocol_unavailable(self.protocol)
            await asyncio.sleep(self.retry_seconds)

    async def run(self) -> None:
        """Connect and process messages until the connection drops."""
        raise NotImplementedError

    # -- what the hub asks of an adapter ---------------------------------------
    def status(self) -> dict:
        return {"protocol": self.protocol, "label": self.label, "state": self.state,
                "detail": self.detail, "pair_kind": self.pair_kind}

    async def set(self, native_id: str, changes: dict[str, Any]) -> None:
        raise AdapterError(f"{self.label} devices can't be controlled yet")

    async def pair(self, params: dict) -> dict:
        raise AdapterError(f"{self.label} doesn't support adding devices here")

    async def remove(self, native_id: str) -> None:
        """Forget a device on the radio side. The hub removes it from CLOAK either way."""

    def require_connected(self) -> None:
        if self.state != "connected":
            raise AdapterError(f"{self.label} isn't running"
                               + (f" ({self.detail})" if self.detail else "")
                               + ". See Settings › Smart home.")
