"""The relays CLOAK and phones meet on.

These are ordinary public Nostr relays (nostr.com, NIP-01), run by many different people
and free to use without an account. CLOAK uses only "ephemeral" messages, which relays
pass on and don't keep. Everything inside is encrypted; a relay sees random-looking
addresses that change daily, sizes, times and IP addresses.

CLOAK keeps WANT relays connected. Each is tested by sending itself a message, at the
start and every so often; one that stops delivering is dropped and the next one is used.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import random
import secrets
import time
from typing import Awaitable, Callable

from cryptography.hazmat.primitives.asymmetric import ec

log = logging.getLogger("cloak.link")

KIND = 22876            # in the "ephemeral" range: passed on, never stored
WANT = 5
TEST_EVERY = 20 * 60
MAX_EVENT = 64 * 1024

# Tried in this order; the phone app has the same list (companion/relays.js, checked by a test).
RELAYS = [
    "wss://relay.ditto.pub", "wss://nos.lol", "wss://relay.primal.net", "wss://bucket.coracle.social",
    "wss://relay.snort.social", "wss://offchain.pub", "wss://nostr.bitcoiner.social", "wss://relay.illuminodes.com",
    "wss://nostr.mom", "wss://purplerelay.com", "wss://relay.nostr.net", "wss://nostr.data.haus",
    "wss://relay.nostriches.club", "wss://nostr-01.yakihonne.com", "wss://nostr.sathoarder.com", "wss://relay.sigit.io",
    "wss://relay.binaryrobot.com", "wss://freelay.sovbit.host", "wss://nostr.islandarea.net", "wss://nostr.girino.org",
    "wss://nostr.hifish.org", "wss://nostr.stakey.net", "wss://nostr.rtvslawenia.com", "wss://schnorr.me",
]

# ---------------------------------------------------------------------------
# Relays want every message signed (BIP-340). The keys are thrown away, so the
# signature says nothing about whose CLOAK it is.
# ---------------------------------------------------------------------------
_CURVE = ec.SECP256K1()
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141


def _mul(k: int) -> tuple[int, int]:
    p = ec.derive_private_key(k, _CURVE).public_key().public_numbers()
    return p.x, p.y


def _tagged(tag: str, data: bytes) -> bytes:
    t = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(t + t + data).digest()


class Signer:
    def __init__(self, secret: bytes | None = None):
        d = int.from_bytes(secret, "big") if secret else secrets.randbelow(_N - 1) + 1
        x, y = _mul(d)
        self._d, self.public = d if y % 2 == 0 else _N - d, x.to_bytes(32, "big")

    def sign(self, msg: bytes, aux: bytes | None = None) -> bytes:
        t = self._d ^ int.from_bytes(_tagged("BIP0340/aux", os.urandom(32) if aux is None else aux), "big")
        k = int.from_bytes(_tagged("BIP0340/nonce", t.to_bytes(32, "big") + self.public + msg), "big") % _N
        rx, ry = _mul(k)
        k, r = k if ry % 2 == 0 else _N - k, rx.to_bytes(32, "big")
        e = int.from_bytes(_tagged("BIP0340/challenge", r + self.public + msg), "big") % _N
        return r + ((k + e * self._d) % _N).to_bytes(32, "big")

    def event(self, box: str, content: str) -> dict:
        tags, now = [["d", box]], int(time.time())
        raw = json.dumps([0, self.public.hex(), now, KIND, tags, content], separators=(",", ":"), ensure_ascii=False)
        eid = hashlib.sha256(raw.encode()).digest()
        return {"id": eid.hex(), "pubkey": self.public.hex(), "created_at": now, "kind": KIND, "tags": tags,
                "content": content, "sig": self.sign(eid).hex()}


# ---------------------------------------------------------------------------
class Relay:
    def __init__(self, pool: "Relays", url: str):
        self.pool, self.url, self.ws, self.ok = pool, url, None, False
        self.signer, self.testbox, self._echo = Signer(), secrets.token_hex(16), asyncio.Event()

    async def subscribe(self) -> None:
        # The same name again replaces the previous subscription
        await self.ws.send(json.dumps(["REQ", "c", {"kinds": [KIND], "#d": sorted(self.pool.boxes) + [self.testbox], "limit": 0}]))

    async def send(self, box: str, frame: bytes) -> bool:
        try:
            await asyncio.wait_for(self.ws.send(json.dumps(["EVENT", self.signer.event(box, base64.b64encode(frame).decode())])), 5)
            return True
        except Exception:  # noqa: BLE001 - reading notices the broken connection and replaces it
            return False

    async def _test(self) -> None:
        """Send ourselves something. Relays come and go; only delivery counts."""
        while True:
            for _ in range(3):
                self._echo.clear()
                await self.send(self.testbox, os.urandom(48))
                try:
                    await asyncio.wait_for(self._echo.wait(), 8)
                    break
                except TimeoutError:
                    continue
            else:
                raise ConnectionError("doesn't deliver")
            if not self.ok:
                self.ok = True
                self.pool.changed()
            await asyncio.sleep(TEST_EVERY * random.uniform(0.8, 1.2))

    async def _read(self) -> None:
        async for raw in self.ws:
            try:
                m = json.loads(raw)
                if m[0] == "EVENT":
                    ev = m[2]
                    box = next((t[1] for t in ev["tags"] if t[0] == "d"), "")
                    if box == self.testbox:
                        self._echo.set()
                    elif box in self.pool.boxes and len(ev["content"]) <= MAX_EVENT:
                        await self.pool.on_frame(box, base64.b64decode(ev["content"], validate=True), self)
                elif m[0] == "CLOSED":
                    raise ConnectionError(str(m[2:])[:100])
            except (ValueError, KeyError, IndexError, TypeError):
                continue                    # a relay may send anything; ignore what isn't ours
        raise ConnectionError("closed")

    async def run(self) -> None:
        async with self.pool.connect(self.url) as self.ws:
            await self.subscribe()
            jobs = [asyncio.create_task(self._read()), asyncio.create_task(self._test())]
            try:
                done, _ = await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
                for t in done:
                    t.result()
            finally:
                for t in jobs:
                    t.cancel()
                await asyncio.gather(*jobs, return_exceptions=True)
                self.ok = False
                self.pool.changed()


def _connect(url: str):
    import websockets
    return websockets.connect(url, open_timeout=10, close_timeout=2, ping_interval=30, ping_timeout=20, max_size=256 * 1024)


class Relays:
    """Keeps WANT working relays connected and hands over whatever arrives for our boxes."""

    def __init__(self, on_frame: Callable[[str, bytes, Relay], Awaitable[None]], changed: Callable[[], None] = lambda: None,
                 urls: list[str] | None = None, connect=_connect):
        self.on_frame, self.changed, self.urls, self.connect = on_frame, changed, list(urls or RELAYS), connect
        self.boxes: set[str] = set()
        self.up: dict[str, Relay] = {}
        self._rest: dict[str, tuple[float, int]] = {}     # url -> (not before, failures)

    def ready(self) -> list[Relay]:
        return [r for r in self.up.values() if r.ok]

    async def set_boxes(self, boxes: set[str]) -> None:
        if boxes == self.boxes:
            return
        self.boxes = set(boxes)
        for r in list(self.up.values()):
            if r.ws is not None:
                try:
                    await asyncio.wait_for(r.subscribe(), 5)
                except Exception:  # noqa: BLE001 - it reconnects and subscribes then
                    pass

    async def _keep(self, url: str) -> None:
        r = Relay(self, url)
        self.up[url] = r
        began = time.monotonic()
        try:
            await r.run()
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            log.info("relay %s: %s", url, str(e)[:120] or type(e).__name__)
        finally:
            self.up.pop(url, None)
        if not self.ready():
            # Nothing works, so it's most likely our own internet: keep trying, and hold it against nobody
            self._rest[url] = (time.monotonic() + random.uniform(8, 20), self._rest.get(url, (0, 0))[1])
            return
        fails = 0 if time.monotonic() - began > 600 else self._rest.get(url, (0, 0))[1] + 1
        self._rest[url] = (time.monotonic() + min(3600, 5 * 3 ** fails) * random.uniform(0.8, 1.2), fails)

    async def run(self) -> None:
        tasks: dict[str, asyncio.Task] = {}
        try:
            while True:
                tasks = {u: t for u, t in tasks.items() if not t.done()}
                now = time.monotonic()
                free = [u for u in self.urls if u not in tasks and self._rest.get(u, (0, 0))[0] <= now]
                for u in free[:max(0, WANT - len(tasks))]:
                    tasks[u] = asyncio.create_task(self._keep(u))
                if tasks:
                    await asyncio.wait(tasks.values(), timeout=5, return_when=asyncio.FIRST_COMPLETED)
                else:
                    await asyncio.sleep(5)
        finally:
            for t in tasks.values():
                t.cancel()
            await asyncio.gather(*tasks.values(), return_exceptions=True)
