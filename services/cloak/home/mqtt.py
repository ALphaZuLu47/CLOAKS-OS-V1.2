"""A small asyncio wrapper round paho-mqtt (Debian: python3-paho-mqtt).

paho runs its network loop in its own thread; messages are handed to the
asyncio loop with call_soon_threadsafe so adapters stay single-threaded.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, Callable


class MqttLink:
    def __init__(self, host: str = "127.0.0.1", port: int = 1883, client_id: str = "cloakd-home"):
        self.host, self.port, self.client_id = host, port, client_id
        self._client = None
        self._handler: Callable[[str, bytes], None] | None = None
        self._closed: asyncio.Future | None = None

    async def connect(self, handler: Callable[[str, bytes], None], subscriptions: list[str]) -> None:
        import paho.mqtt.client as mqtt

        loop = asyncio.get_running_loop()
        connected: asyncio.Future = loop.create_future()
        self._closed = loop.create_future()
        self._handler = handler
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=self.client_id)

        def on_connect(_c, _u, _flags, reason, _props):
            if reason.is_failure:
                loop.call_soon_threadsafe(_set_exc, connected, ConnectionError(f"MQTT refused: {reason}"))
            else:
                for s in subscriptions:
                    c.subscribe(s)
                loop.call_soon_threadsafe(_set_result, connected, True)

        def on_message(_c, _u, msg):
            loop.call_soon_threadsafe(self._dispatch, msg.topic, msg.payload)

        def on_disconnect(_c, _u, _flags, reason, _props):
            loop.call_soon_threadsafe(_set_result, self._closed, str(reason))

        c.on_connect, c.on_message, c.on_disconnect = on_connect, on_message, on_disconnect
        await loop.run_in_executor(None, lambda: c.connect(self.host, self.port, keepalive=30))
        c.loop_start()
        self._client = c
        await asyncio.wait_for(connected, 10)

    def _dispatch(self, topic: str, payload: bytes) -> None:
        if self._handler:
            self._handler(topic, payload)

    async def wait_closed(self) -> str:
        return await self._closed

    def publish(self, topic: str, payload: Any) -> None:
        if self._client is None:
            raise ConnectionError("not connected")
        data = payload if isinstance(payload, (str, bytes)) else json.dumps(payload)
        self._client.publish(topic, data)

    async def close(self) -> None:
        if self._client is not None:
            self._client.loop_stop()
            self._client.disconnect()
            self._client = None


def _set_result(f: asyncio.Future, v) -> None:
    if not f.done():
        f.set_result(v)


def _set_exc(f: asyncio.Future, e: Exception) -> None:
    if not f.done():
        f.set_exception(e)
