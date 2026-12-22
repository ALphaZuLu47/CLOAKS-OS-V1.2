"""Personal information: calendar events, notes, tasks, timers and alarms.

The ``Pim`` class is the only code that touches these tables. The HTTP routes and
the assistant's tools both call it, so a request from the assistant goes through
exactly the same validation as one from the touchscreen.

Times are stored as naive local wall-clock ISO strings (``YYYY-MM-DDTHH:MM:SS``)
in the device's time zone; aware inputs are converted to local time.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..common.auth import Principal
from ..common.events import EventBus
from ..common.storage import Storage
from ..core import Core, get_core, require

MIGRATIONS = [
    """
    CREATE TABLE notes (
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL DEFAULT '',
        body TEXT NOT NULL DEFAULT '',
        pinned INTEGER NOT NULL DEFAULT 0,
        created_by INTEGER,
        created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE tasks (
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        done INTEGER NOT NULL DEFAULT 0,
        due_date TEXT,
        created_by INTEGER,
        created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        completed_at TEXT
    );
    CREATE TABLE events (
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        starts_at TEXT NOT NULL,
        ends_at TEXT NOT NULL,
        all_day INTEGER NOT NULL DEFAULT 0,
        location TEXT NOT NULL DEFAULT '',
        created_by INTEGER,
        created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );
    CREATE INDEX events_starts ON events(starts_at);
    CREATE TABLE timers (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('timer','alarm')),
        label TEXT NOT NULL DEFAULT '',
        fires_at TEXT NOT NULL,
        duration_s INTEGER,
        state TEXT NOT NULL DEFAULT 'active' CHECK (state IN ('active','fired','cancelled')),
        created_by INTEGER,
        created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    )
    """,
    # Task lists, assignees, and a change stamp so phones can sync just what changed.
    """
    CREATE TABLE task_lists (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE,
        color TEXT NOT NULL DEFAULT '#5B8DEF',
        sort INTEGER NOT NULL DEFAULT 0
    );
    INSERT INTO task_lists (name, color, sort) VALUES ('Home', '#5B8DEF', 1), ('Shopping', '#3BB273', 2), ('Errands', '#F2A33A', 3);
    ALTER TABLE tasks ADD COLUMN list_id INTEGER REFERENCES task_lists(id) ON DELETE SET NULL;
    ALTER TABLE tasks ADD COLUMN assigned_to INTEGER;
    ALTER TABLE tasks ADD COLUMN completed_by INTEGER;
    ALTER TABLE tasks ADD COLUMN updated_at TEXT;
    UPDATE tasks SET list_id = 1, updated_at = created_at
    """,
]
_UNSET = object()
COLORS = ["#5B8DEF", "#3BB273", "#F2A33A", "#B68CF0", "#E86F9A", "#4FC1C6", "#E8705F"]

ISO = "%Y-%m-%dT%H:%M:%S"


class PimError(ValueError):
    pass


def to_local(value: str | datetime) -> datetime:
    """Parse an ISO date/time and return naive local time."""
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(value.strip())
        except ValueError as e:
            raise PimError(f"Not a valid date and time: {value!r}") from e
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt.replace(microsecond=0)


def _date(value: str | None) -> str | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as e:
        raise PimError(f"Not a valid date: {value!r}") from e


class Pim:
    def __init__(self, storage: Storage, bus: EventBus):
        self.db = storage
        self.bus = bus
        storage.migrate("pim", MIGRATIONS)

    # ---- notes -----------------------------------------------------------
    def list_notes(self) -> list[dict]:
        return self.db.query("SELECT * FROM notes ORDER BY pinned DESC, updated_at DESC, id DESC")

    def get_note(self, note_id: int) -> dict:
        row = self.db.one("SELECT * FROM notes WHERE id=?", (note_id,))
        if not row:
            raise LookupError("No such note")
        return row

    def create_note(self, title: str, body: str = "", pinned: bool = False, user_id: int | None = None) -> dict:
        if not (title.strip() or body.strip()):
            raise PimError("A note needs a title or some text")
        nid = self.db.execute(
            "INSERT INTO notes (title, body, pinned, created_by) VALUES (?, ?, ?, ?)",
            (title.strip(), body, int(pinned), user_id),
        )
        note = self.get_note(nid)
        self.bus.publish("pim.note.created", {"id": nid})
        return note

    def update_note(self, note_id: int, **fields) -> dict:
        self.get_note(note_id)
        sets = {k: v for k, v in fields.items() if k in ("title", "body", "pinned") and v is not None}
        if "pinned" in sets:
            sets["pinned"] = int(sets["pinned"])
        if sets:
            cols = ", ".join(f"{k}=?" for k in sets)
            self.db.execute(
                f"UPDATE notes SET {cols}, updated_at=datetime('now','localtime') WHERE id=?",
                (*sets.values(), note_id),
            )
            self.bus.publish("pim.note.updated", {"id": note_id})
        return self.get_note(note_id)

    def delete_note(self, note_id: int) -> None:
        if not self.db.execute("DELETE FROM notes WHERE id=?", (note_id,)):
            raise LookupError("No such note")
        self.bus.publish("pim.note.deleted", {"id": note_id})

    # ---- task lists ------------------------------------------------------
    def list_lists(self) -> list[dict]:
        return self.db.query(
            "SELECT l.*, (SELECT COUNT(*) FROM tasks t WHERE t.list_id=l.id AND t.done=0) AS open "
            "FROM task_lists l ORDER BY sort, id")

    def create_list(self, name: str, color: str | None = None) -> dict:
        name = name.strip()
        if not name:
            raise PimError("A list needs a name")
        if self.db.one("SELECT 1 AS x FROM task_lists WHERE name=?", (name,)):
            raise PimError("There's already a list with that name")
        n = self.db.one("SELECT COUNT(*) AS n FROM task_lists")["n"]
        lid = self.db.execute("INSERT INTO task_lists (name, color, sort) VALUES (?, ?, ?)",
                              (name, color or COLORS[n % len(COLORS)], n + 1))
        self.bus.publish("pim.list.created", {"id": lid})
        return self.db.one("SELECT * FROM task_lists WHERE id=?", (lid,))

    def update_list(self, list_id: int, name: str | None = None, color: str | None = None) -> dict:
        if not self.db.one("SELECT 1 AS x FROM task_lists WHERE id=?", (list_id,)):
            raise LookupError("No such list")
        if name is not None:
            if not name.strip():
                raise PimError("A list needs a name")
            other = self.db.one("SELECT id FROM task_lists WHERE name=?", (name.strip(),))
            if other and other["id"] != list_id:
                raise PimError("There's already a list with that name")
            self.db.execute("UPDATE task_lists SET name=? WHERE id=?", (name.strip(), list_id))
        if color is not None:
            self.db.execute("UPDATE task_lists SET color=? WHERE id=?", (color, list_id))
        self.bus.publish("pim.list.updated", {"id": list_id})
        return self.db.one("SELECT * FROM task_lists WHERE id=?", (list_id,))

    def delete_list(self, list_id: int) -> None:
        lists = self.db.query("SELECT id FROM task_lists ORDER BY sort, id")
        if not any(l["id"] == list_id for l in lists):
            raise LookupError("No such list")
        if len(lists) < 2:
            raise PimError("Keep at least one list")
        first = next(l["id"] for l in lists if l["id"] != list_id)
        self.db.execute("UPDATE tasks SET list_id=?, updated_at=datetime('now','localtime') WHERE list_id=?", (first, list_id))
        self.db.execute("DELETE FROM task_lists WHERE id=?", (list_id,))
        self.bus.publish("pim.list.deleted", {"id": list_id, "moved_to": first})

    # ---- tasks -----------------------------------------------------------
    def list_tasks(self, include_done: bool = True, list_id: int | None = None,
                   assigned_to: int | None = None, since: str | None = None) -> list[dict]:
        where, args = [], []
        if not include_done:
            where.append("done=0")
        if list_id is not None:
            where.append("list_id=?"); args.append(list_id)
        if assigned_to is not None:
            where.append("assigned_to=?"); args.append(assigned_to)
        if since:
            where.append("COALESCE(updated_at, created_at) > ?"); args.append(since)
        sql = "SELECT * FROM tasks" + (" WHERE " + " AND ".join(where) if where else "")
        rows = self.db.query(sql + " ORDER BY done, due_date IS NULL, due_date, id", tuple(args))
        for r in rows:
            r["done"] = bool(r["done"])
        return rows

    def get_task(self, task_id: int) -> dict:
        row = self.db.one("SELECT * FROM tasks WHERE id=?", (task_id,))
        if not row:
            raise LookupError("No such task")
        row["done"] = bool(row["done"])
        return row

    def _check_refs(self, list_id, assigned_to) -> None:
        if list_id is not None and list_id is not _UNSET and not self.db.one("SELECT 1 AS x FROM task_lists WHERE id=?", (list_id,)):
            raise PimError("No such list")
        if assigned_to is not None and assigned_to is not _UNSET and not self.db.one("SELECT 1 AS x FROM users WHERE id=?", (assigned_to,)):
            raise PimError("No such person")

    def _event(self, kind: str, task: dict, by: int | None) -> None:
        self.bus.publish(f"pim.task.{kind}", {"id": task["id"], "title": task["title"], "by": by,
                                              "created_by": task["created_by"], "assigned_to": task["assigned_to"],
                                              "list_id": task["list_id"]})

    def create_task(self, title: str, due_date: str | None = None, user_id: int | None = None,
                    list_id: int | None = None, assigned_to: int | None = None) -> dict:
        title = title.strip()
        if not title:
            raise PimError("A task needs a title")
        self._check_refs(list_id, assigned_to)
        if list_id is None:
            first = self.db.one("SELECT id FROM task_lists ORDER BY sort, id LIMIT 1")
            list_id = first["id"] if first else None
        tid = self.db.execute(
            "INSERT INTO tasks (title, due_date, created_by, list_id, assigned_to, updated_at) "
            "VALUES (?, ?, ?, ?, ?, datetime('now','localtime'))",
            (title, _date(due_date), user_id, list_id, assigned_to),
        )
        task = self.get_task(tid)
        self._event("created", task, user_id)
        if assigned_to is not None and assigned_to != user_id:
            self._event("assigned", task, user_id)
        return task

    def update_task(self, task_id: int, title: str | None = None, done: bool | None = None,
                    due_date: str | None = None, list_id=_UNSET, assigned_to=_UNSET,
                    user_id: int | None = None) -> dict:
        before = self.get_task(task_id)
        self._check_refs(list_id, assigned_to)
        if title is not None:
            if not title.strip():
                raise PimError("A task needs a title")
            self.db.execute("UPDATE tasks SET title=? WHERE id=?", (title.strip(), task_id))
        if due_date is not None:
            self.db.execute("UPDATE tasks SET due_date=? WHERE id=?", (_date(due_date), task_id))
        if list_id is not _UNSET and list_id is not None:
            self.db.execute("UPDATE tasks SET list_id=? WHERE id=?", (list_id, task_id))
        if assigned_to is not _UNSET:
            self.db.execute("UPDATE tasks SET assigned_to=? WHERE id=?", (assigned_to, task_id))
        if done is not None:
            self.db.execute(
                "UPDATE tasks SET done=?, completed_at=CASE WHEN ? THEN datetime('now','localtime') END, "
                "completed_by=CASE WHEN ? THEN ? END WHERE id=?",
                (int(done), int(done), int(done), user_id, task_id),
            )
        self.db.execute("UPDATE tasks SET updated_at=datetime('now','localtime') WHERE id=?", (task_id,))
        task = self.get_task(task_id)
        self.bus.publish("pim.task.updated", {"id": task_id})
        if done and not before["done"]:
            self._event("completed", task, user_id)
        if assigned_to is not _UNSET and assigned_to is not None and assigned_to != before["assigned_to"] and assigned_to != user_id:
            self._event("assigned", task, user_id)
        return task

    def delete_task(self, task_id: int) -> None:
        if not self.db.execute("DELETE FROM tasks WHERE id=?", (task_id,)):
            raise LookupError("No such task")
        self.bus.publish("pim.task.deleted", {"id": task_id})

    # ---- calendar --------------------------------------------------------
    def list_events(self, start: str | None = None, end: str | None = None) -> list[dict]:
        """Events overlapping [start, end). Defaults to today."""
        s = to_local(start) if start else datetime.combine(date.today(), datetime.min.time())
        e = to_local(end) if end else s + timedelta(days=1)
        rows = self.db.query(
            "SELECT * FROM events WHERE starts_at < ? AND ends_at > ? ORDER BY starts_at, id",
            (e.strftime(ISO), s.strftime(ISO)),
        )
        for r in rows:
            r["all_day"] = bool(r["all_day"])
        return rows

    def get_event(self, event_id: int) -> dict:
        row = self.db.one("SELECT * FROM events WHERE id=?", (event_id,))
        if not row:
            raise LookupError("No such event")
        row["all_day"] = bool(row["all_day"])
        return row

    def create_event(self, title: str, starts_at: str, ends_at: str | None = None,
                     all_day: bool = False, location: str = "", user_id: int | None = None) -> dict:
        title = title.strip()
        if not title:
            raise PimError("An event needs a title")
        start = to_local(starts_at)
        if all_day:
            start = datetime.combine(start.date(), datetime.min.time())
            end = to_local(ends_at) if ends_at else start + timedelta(days=1)
        else:
            end = to_local(ends_at) if ends_at else start + timedelta(hours=1)
        if end <= start:
            raise PimError("An event must end after it starts")
        eid = self.db.execute(
            "INSERT INTO events (title, starts_at, ends_at, all_day, location, created_by) VALUES (?, ?, ?, ?, ?, ?)",
            (title, start.strftime(ISO), end.strftime(ISO), int(all_day), location.strip(), user_id),
        )
        self.bus.publish("pim.event.created", {"id": eid})
        return self.get_event(eid)

    def delete_event(self, event_id: int) -> None:
        if not self.db.execute("DELETE FROM events WHERE id=?", (event_id,)):
            raise LookupError("No such event")
        self.bus.publish("pim.event.deleted", {"id": event_id})

    # ---- timers and alarms ------------------------------------------------
    def list_timers(self, active_only: bool = True) -> list[dict]:
        where = "WHERE state='active'" if active_only else ""
        return self.db.query(f"SELECT * FROM timers {where} ORDER BY fires_at")

    def create_timer(self, seconds: int, label: str = "", user_id: int | None = None) -> dict:
        if not (1 <= seconds <= 24 * 3600):
            raise PimError("A timer must be between 1 second and 24 hours")
        fires = datetime.now().replace(microsecond=0) + timedelta(seconds=seconds)
        tid = self.db.execute(
            "INSERT INTO timers (kind, label, fires_at, duration_s, created_by) VALUES ('timer', ?, ?, ?, ?)",
            (label.strip(), fires.strftime(ISO), seconds, user_id),
        )
        self.bus.publish("pim.timer.created", {"id": tid})
        return self.db.one("SELECT * FROM timers WHERE id=?", (tid,))

    def create_alarm(self, at: str, label: str = "", user_id: int | None = None) -> dict:
        """``at`` is HH:MM (next occurrence) or a full ISO date and time."""
        now = datetime.now().replace(microsecond=0)
        if len(at.strip()) <= 5 and ":" in at:
            try:
                hh, mm = (int(x) for x in at.strip().split(":"))
                fires = now.replace(hour=hh, minute=mm, second=0)
            except ValueError as e:
                raise PimError(f"Not a valid time: {at!r}") from e
            if fires <= now:
                fires += timedelta(days=1)
        else:
            fires = to_local(at)
            if fires <= now:
                raise PimError("That time has already passed")
        tid = self.db.execute(
            "INSERT INTO timers (kind, label, fires_at, created_by) VALUES ('alarm', ?, ?, ?)",
            (label.strip(), fires.strftime(ISO), user_id),
        )
        self.bus.publish("pim.alarm.created", {"id": tid})
        return self.db.one("SELECT * FROM timers WHERE id=?", (tid,))

    def cancel_timer(self, timer_id: int) -> None:
        if not self.db.execute(
            "UPDATE timers SET state='cancelled' WHERE id=? AND state='active'", (timer_id,)
        ):
            raise LookupError("No active timer or alarm with that id")
        self.bus.publish("pim.timer.cancelled", {"id": timer_id})

    def fire_due(self, now: datetime | None = None) -> list[dict]:
        now = (now or datetime.now()).replace(microsecond=0)
        due = self.db.query(
            "SELECT * FROM timers WHERE state='active' AND fires_at <= ?", (now.strftime(ISO),)
        )
        for t in due:
            self.db.execute("UPDATE timers SET state='fired' WHERE id=?", (t["id"],))
            self.bus.publish(f"pim.{t['kind']}.fired", {"id": t["id"], "label": t["label"]})
        return due

    async def run_scheduler(self) -> None:
        while True:
            self.fire_due()
            await asyncio.sleep(1)


# ---------------------------------------------------------------------------
# HTTP routes
# ---------------------------------------------------------------------------
router = APIRouter(tags=["pim"])


def pim(core: Core = Depends(get_core)) -> Pim:
    return core.modules["pim"]


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except PimError as e:
        raise HTTPException(422, str(e)) from e


class NoteIn(BaseModel):
    title: str = Field("", max_length=200)
    body: str = Field("", max_length=20000)
    pinned: bool = False


class NotePatch(BaseModel):
    title: str | None = Field(None, max_length=200)
    body: str | None = Field(None, max_length=20000)
    pinned: bool | None = None


class TaskIn(BaseModel):
    title: str = Field(max_length=200)
    due_date: str | None = None
    list_id: int | None = None
    assigned_to: int | None = None


class TaskPatch(BaseModel):
    title: str | None = Field(None, max_length=200)
    done: bool | None = None
    due_date: str | None = None
    list_id: int | None = None
    assigned_to: int | None = None      # send null to unassign


class ListIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    color: str | None = Field(None, pattern=r"^#[0-9A-Fa-f]{6}$")


class ListPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=40)
    color: str | None = Field(None, pattern=r"^#[0-9A-Fa-f]{6}$")


class EventIn(BaseModel):
    title: str = Field(max_length=200)
    starts_at: str
    ends_at: str | None = None
    all_day: bool = False
    location: str = Field("", max_length=200)


class TimerIn(BaseModel):
    kind: Literal["timer", "alarm"] = "timer"
    seconds: int | None = None
    at: str | None = None
    label: str = Field("", max_length=80)


@router.get("/notes")
def list_notes(_: Principal = Depends(require("pim:read")), p: Pim = Depends(pim)):
    return p.list_notes()


@router.post("/notes", status_code=201)
def create_note(body: NoteIn, u: Principal = Depends(require("pim:write")), p: Pim = Depends(pim)):
    return _call(p.create_note, body.title, body.body, body.pinned, u.user_id)


@router.patch("/notes/{note_id}")
def update_note(note_id: int, body: NotePatch, _: Principal = Depends(require("pim:write")), p: Pim = Depends(pim)):
    return _call(p.update_note, note_id, **body.model_dump())


@router.delete("/notes/{note_id}")
def delete_note(note_id: int, _: Principal = Depends(require("pim:write")), p: Pim = Depends(pim)):
    _call(p.delete_note, note_id)
    return {"ok": True}


@router.get("/tasks/lists")
def list_lists(_: Principal = Depends(require("pim:read")), p: Pim = Depends(pim)):
    return p.list_lists()


@router.post("/tasks/lists", status_code=201)
def create_list(body: ListIn, _: Principal = Depends(require("pim:write")), p: Pim = Depends(pim)):
    return _call(p.create_list, body.name, body.color)


@router.patch("/tasks/lists/{list_id}")
def update_list(list_id: int, body: ListPatch, _: Principal = Depends(require("pim:write")), p: Pim = Depends(pim)):
    return _call(p.update_list, list_id, body.name, body.color)


@router.delete("/tasks/lists/{list_id}")
def delete_list(list_id: int, _: Principal = Depends(require("pim:write")), p: Pim = Depends(pim)):
    _call(p.delete_list, list_id)
    return {"ok": True}


@router.get("/tasks")
def list_tasks(include_done: bool = True, list_id: int | None = None, assigned_to: int | None = None,
               since: str | None = None, _: Principal = Depends(require("pim:read")), p: Pim = Depends(pim)):
    return p.list_tasks(include_done, list_id, assigned_to, since)


@router.post("/tasks", status_code=201)
def create_task(body: TaskIn, u: Principal = Depends(require("pim:write")), p: Pim = Depends(pim)):
    return _call(p.create_task, body.title, body.due_date, u.user_id, body.list_id, body.assigned_to)


@router.patch("/tasks/{task_id}")
def update_task(task_id: int, body: TaskPatch, u: Principal = Depends(require("pim:write")), p: Pim = Depends(pim)):
    sent = body.model_fields_set
    return _call(p.update_task, task_id, body.title, body.done, body.due_date,
                 body.list_id if "list_id" in sent else _UNSET,
                 body.assigned_to if "assigned_to" in sent else _UNSET, u.user_id)


@router.delete("/tasks/{task_id}")
def delete_task(task_id: int, _: Principal = Depends(require("pim:write")), p: Pim = Depends(pim)):
    _call(p.delete_task, task_id)
    return {"ok": True}


@router.get("/events")
def list_events(start: str | None = Query(None), end: str | None = Query(None),
                _: Principal = Depends(require("pim:read")), p: Pim = Depends(pim)):
    return _call(p.list_events, start, end)


@router.post("/events", status_code=201)
def create_event(body: EventIn, u: Principal = Depends(require("pim:write")), p: Pim = Depends(pim)):
    return _call(p.create_event, body.title, body.starts_at, body.ends_at, body.all_day, body.location, u.user_id)


@router.delete("/events/{event_id}")
def delete_event(event_id: int, _: Principal = Depends(require("pim:write")), p: Pim = Depends(pim)):
    _call(p.delete_event, event_id)
    return {"ok": True}


@router.get("/timers")
def list_timers(_: Principal = Depends(require("pim:read")), p: Pim = Depends(pim)):
    return p.list_timers()


@router.post("/timers", status_code=201)
def create_timer(body: TimerIn, u: Principal = Depends(require("pim:write")), p: Pim = Depends(pim)):
    if body.kind == "timer":
        if body.seconds is None:
            raise HTTPException(422, "A timer needs 'seconds'")
        return _call(p.create_timer, body.seconds, body.label, u.user_id)
    if not body.at:
        raise HTTPException(422, "An alarm needs 'at'")
    return _call(p.create_alarm, body.at, body.label, u.user_id)


@router.delete("/timers/{timer_id}")
def cancel_timer(timer_id: int, _: Principal = Depends(require("pim:write")), p: Pim = Depends(pim)):
    _call(p.cancel_timer, timer_id)
    return {"ok": True}
