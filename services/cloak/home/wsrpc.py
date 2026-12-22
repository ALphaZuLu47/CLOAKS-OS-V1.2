"""Request/response over a WebSocket, as used by Z-Wave JS Server and the Matter server.

Both send JSON messages; requests carry an id and the server answers with a
result carrying the same id, while events arrive unprompted.
"""
from __future__ import annotations

import asyncio
import itertools
import json
from typing import Any, Awaitable, Callable


class RpcError(Exception):
    pass


class WsRpc:
    def __init__(self, ws, id_field: str, on_event: Callable[[dict], None],
                 is_result: Callable[[dict], bool], result_of: Callable[[dict], Any]):
        self.ws = ws
        self.id_field = id_field
        self.on_event = on_event
        self.is_result = is_result
        self.result_of = result_of
        self._ids = itertools.count(1)
        self._waiting: dict[str, asyncio.Future] = {}

    async def call(self, command: str, timeout: float = 30, **args) -> Any:
        mid = str(next(self._ids))
        fut = asyncio.get_running_loop().create_future()
        self._waiting[mid] = fut
        await self.ws.send(json.dumps({self.id_field: mid, "command": command, **args}))
        try:
            return await asyncio.wait_for(fut, timeout)
        finally:
            self._waiting.pop(mid, None)

    async def recv_json(self) -> dict:
        return json.loads(await self.ws.recv())

    async def pump(self) -> None:
        """Read messages until the socket closes."""
        while True:
            msg = await self.recv_json()
            self.feed(msg)

    def feed(self, msg: dict) -> None:
        if self.is_result(msg):
            fut = self._waiting.get(str(msg.get(self.id_field)))
            if fut and not fut.done():
                try:
                    fut.set_result(self.result_of(msg))
                except RpcError as e:
                    fut.set_exception(e)
        else:
            self.on_event(msg)


async def default_connect(url: str):
    import websockets
    return await websockets.connect(url, max_size=32 * 1024 * 1024, open_timeout=10)


Connector = Callable[[str], Awaitable[Any]]
