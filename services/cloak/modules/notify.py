"""/api/v1/notifications: a household notification store.

Other modules raise notifications by publishing events; this module turns the
ones people need to see (a timer finishing, an alarm) into stored notifications
and re-publishes ``notify.created`` for the shell.
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..common.auth import Principal
from ..core import Core, get_core, require

MIGRATIONS = [
    """
    CREATE TABLE notifications (
        id INTEGER PRIMARY KEY,
        source TEXT NOT NULL,
        title TEXT NOT NULL,
        body TEXT NOT NULL DEFAULT '',
        priority TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('low','normal','high')),
        dismissed INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    )
    """
]


class Notifications:
    def __init__(self, core: Core):
        self.core = core
        core.storage.migrate("notify", MIGRATIONS)

    def create(self, source: str, title: str, body: str = "", priority: str = "normal") -> dict:
        # Saying the same thing again replaces the last time it was said (the list shouldn't fill up with one message)
        self.core.storage.execute("UPDATE notifications SET dismissed=1 WHERE dismissed=0 AND source=? AND title=? AND body=?", (source, title, body))
        nid = self.core.storage.execute(
            "INSERT INTO notifications (source, title, body, priority) VALUES (?, ?, ?, ?)",
            (source, title, body, priority),
        )
        n = self.core.storage.one("SELECT * FROM notifications WHERE id=?", (nid,))
        self.core.bus.publish("notify.created", n)
        return n

    def list(self, include_dismissed: bool = False) -> list[dict]:
        where = "" if include_dismissed else "WHERE dismissed=0"
        rows = self.core.storage.query(f"SELECT * FROM notifications {where} ORDER BY id DESC LIMIT 100")
        for r in rows:
            r["dismissed"] = bool(r["dismissed"])
        return rows

    def dismiss(self, nid: int | None = None) -> int:
        if nid is None:
            n = self.core.storage.execute("UPDATE notifications SET dismissed=1 WHERE dismissed=0")
        else:
            n = self.core.storage.execute("UPDATE notifications SET dismissed=1 WHERE id=?", (nid,))
        self.core.bus.publish("notify.dismissed", {"id": nid})
        return n

    def task_assigned(self, d: dict) -> None:
        names = {u["id"]: u["name"] for u in self.core.identity.list_users()}
        if d.get("assigned_to") in names:
            self.create("tasks", f"New task for {names[d['assigned_to']]}",
                        f"{d.get('title', '')}\nFrom {names.get(d.get('by'), 'someone')}")

    async def run(self) -> None:
        """Turn fired timers and alarms, and tasks given to someone, into notifications."""
        q = self.core.bus.subscribe("pim.*")
        try:
            while True:
                ev = await q.get()
                if ev.topic == "pim.task.assigned":
                    self.task_assigned(ev.data)
                if not ev.topic.endswith(".fired"):
                    continue
                kind = ev.topic.split(".")[1]
                label = ev.data.get("label") or ""
                title = ("Timer done" if kind == "timer" else "Alarm") + (f": {label}" if label else "")
                self.create("pim", title, priority="high")
        except asyncio.CancelledError:
            self.core.bus.unsubscribe(q)
            raise


router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field("", max_length=1000)
    priority: str = "normal"


@router.get("")
def list_notifications(include_dismissed: bool = False, _: Principal = Depends(require("notify:read")),
                       core: Core = Depends(get_core)):
    return core.modules["notify"].list(include_dismissed)


@router.post("", status_code=201)
def create_notification(body: NotificationIn, p: Principal = Depends(require("notify:write")),
                        core: Core = Depends(get_core)):
    if body.priority not in ("low", "normal", "high"):
        raise HTTPException(422, "priority must be low, normal or high")
    return core.modules["notify"].create(f"user:{p.user_id}", body.title, body.body, body.priority)


@router.post("/dismiss-all")
def dismiss_all(_: Principal = Depends(require("notify:read")), core: Core = Depends(get_core)):
    return {"dismissed": core.modules["notify"].dismiss()}


@router.post("/{nid}/dismiss")
def dismiss(nid: int, _: Principal = Depends(require("notify:read")), core: Core = Depends(get_core)):
    if not core.modules["notify"].dismiss(nid):
        raise HTTPException(404, "No such notification")
    return {"ok": True}
