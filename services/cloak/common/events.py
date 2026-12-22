"""Internal event bus.

Modules publish events such as ``pim.task.created``; subscribers (the WebSocket
endpoint, the notification module, later automations) receive them.

Milestone 1 runs every module in one process (see docs/adr/0002), so this bus is
in-process. The interface is deliberately the same shape as an MQTT client
(topic + JSON payload) so moving to Mosquitto when modules split into separate
processes changes only this file.
"""
from __future__ import annotations

import asyncio
import fnmatch
import json
import time
from dataclasses import dataclass
from typing import Any


@dataclass
class Event:
    topic: str
    data: dict[str, Any]
    ts: float

    def to_json(self) -> str:
        return json.dumps({"topic": self.topic, "data": self.data, "ts": self.ts})


class EventBus:
    def __init__(self) -> None:
        self._subscribers: list[tuple[str, asyncio.Queue[Event]]] = []

    def subscribe(self, pattern: str = "*", maxsize: int = 256) -> asyncio.Queue[Event]:
        q: asyncio.Queue[Event] = asyncio.Queue(maxsize=maxsize)
        self._subscribers.append((pattern, q))
        return q

    def unsubscribe(self, q: asyncio.Queue[Event]) -> None:
        self._subscribers = [(p, s) for p, s in self._subscribers if s is not q]

    def publish(self, topic: str, data: dict[str, Any] | None = None) -> Event:
        event = Event(topic, data or {}, time.time())
        for pattern, q in list(self._subscribers):
            if fnmatch.fnmatchcase(topic, pattern):
                if q.full():  # a slow client loses its oldest event, never blocks publishers
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                q.put_nowait(event)
        return event
