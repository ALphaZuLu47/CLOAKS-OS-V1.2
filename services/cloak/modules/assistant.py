"""/api/v1/assistant: CLOAK AI, text conversation in Milestone 1.

Request flow:
1. The local intent parser handles routine commands (tasks, notes, timers,
   alarms, today's calendar, weather) with no network and no AI provider.
2. Anything else goes to the AI the household chose in Settings: an on-device
   model (llama.cpp's server, nothing leaves the home), Claude in the cloud, or
   both: the on-device model answers what it can, and requests that are too hard
   for it (it says so, fails, or the request plainly needs more) go to Claude.
   With Claude, "auto" picks the smallest model that suits the request and moves
   up a size only when that one can't manage. See MODELS and difficulty().
3. Either path acts only through TOOLS. Each tool names the permission it needs
   and runs as the signed-in user, so the assistant can never do more than that
   user could do by tapping. Tools marked ``sensitive`` (deleting things) are not
   run straight away: they return a pending action the user confirms on screen.

The API key lives in the encrypted vault. Screens see only a hint of it (its start and last
four characters); the whole key is returned only to the owner, on the device, with their PIN.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Awaitable, Callable

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..common.auth import AuthError, Principal
from ..core import Core, get_core, require

log = logging.getLogger("cloak.assistant")

VAULT_KEY = "assistant.anthropic.api_key"
WORKSPACE = "assistant.anthropic.workspace"      # only for a key that works in several workspaces
INCOMING_KEY = "claude-key.incoming"    # left by cloak-keydrop from the USB stick
KEY_RE = re.compile(r"sk-ant-[A-Za-z0-9_-]{16,250}")
# Smallest, fastest and cheapest first.
MODELS = [("claude-haiku-5-5", "Claude Haiku"), ("claude-sonnet-5-6", "Claude Sonnet"), ("claude-opus-5-6", "Claude Opus")]
MODEL_NAMES = dict(MODELS)
CODING_MODEL = "claude-sonnet-5-6"
LOCAL_PATIENCE = 45     # seconds, when Claude can take over
MAX_HISTORY = 20
MAX_TOOL_ROUNDS = 5
PENDING_TTL = 120


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------
@dataclass
class Tool:
    name: str
    description: str
    schema: dict
    scope: str
    handler: Callable[[Core, Principal, dict], Awaitable[Any]]
    sensitive: bool = False
    summary: Callable[[dict], str] = lambda a: ""


async def _create_task(core, p, a):
    return core.modules["pim"].create_task(a["title"], a.get("due_date"), p.user_id)


async def _list_tasks(core, p, a):
    return core.modules["pim"].list_tasks(include_done=False)


async def _complete_task(core, p, a):
    return core.modules["pim"].update_task(int(a["id"]), done=True)


async def _delete_task(core, p, a):
    core.modules["pim"].delete_task(int(a["id"]))
    return {"deleted": int(a["id"])}


async def _create_note(core, p, a):
    return core.modules["pim"].create_note(a.get("title", ""), a.get("body", ""), False, p.user_id)


async def _list_notes(core, p, a):
    return [{"id": n["id"], "title": n["title"], "body": n["body"][:300]} for n in core.modules["pim"].list_notes()[:20]]


async def _delete_note(core, p, a):
    core.modules["pim"].delete_note(int(a["id"]))
    return {"deleted": int(a["id"])}


async def _create_event(core, p, a):
    return core.modules["pim"].create_event(a["title"], a["starts_at"], a.get("ends_at"),
                                            bool(a.get("all_day", False)), a.get("location", ""), p.user_id)


async def _list_events(core, p, a):
    return core.modules["pim"].list_events(a.get("start"), a.get("end"))


async def _set_timer(core, p, a):
    return core.modules["pim"].create_timer(int(a["seconds"]), a.get("label", ""), p.user_id)


async def _set_alarm(core, p, a):
    return core.modules["pim"].create_alarm(a["at"], a.get("label", ""), p.user_id)


async def _weather(core, p, a):
    s = core.modules["settings"]
    loc = s.get("weather.location")
    if not loc:
        return {"error": "No weather location is set yet. It can be chosen in Settings."}
    try:
        w = await core.modules["weather"].forecast(loc, s.get("locale.units"))
    except ConnectionError as e:
        return {"error": str(e)}
    return {"location": w["location"], "current": w["current"], "today": w["daily"][:1],
            "next_days": w["daily"][1:4], "unit": w["temperature_unit"], "stale": w["stale"]}


async def _media_control(core, p, a):
    from .media import MediaError
    try:
        await core.modules["media"].control(a["action"], None)
    except (MediaError, OSError) as e:
        return {"error": str(e)}
    return {"ok": True}


async def _open_app(core, p, a):
    from .media import MediaError
    try:
        return core.modules["media"].open_app(a["app"])
    except (MediaError, LookupError) as e:
        return {"error": str(e)}


async def _play_podcast(core, p, a):
    from .media import MediaError
    m = core.modules["media"]
    q = a["query"].lower().removeprefix("the ").strip()
    show = next((s for s in m.subscriptions() if q in s["title"].lower()), None)
    if not show:
        return {"error": f"You're not subscribed to a podcast called “{a['query']}”. Subscribe in Media › Podcasts."}
    try:
        data = await m.episodes(show["id"])
        if not data["episodes"]:
            return {"error": "That podcast has no episodes yet."}
        return await m.play_episode(show["id"], data["episodes"][0]["guid"])
    except (MediaError, LookupError) as e:
        return {"error": str(e)}


async def _build_extension(core, p, a):
    from ..extensions import ExtensionError
    try:
        meta = await core.modules["developer"].generate(p, a["request"])
    except ExtensionError as e:
        return {"error": str(e)}
    return {"proposal": meta["id"], "name": meta["manifest"].get("name"), "passed_checks": meta["ok"],
            "problems": meta["problems"][:5],
            "next_step": "The owner reviews and installs it in Settings › Developer (PIN required)."}


S = lambda props, req=(): {"type": "object", "properties": props, "required": list(req)}  # noqa: E731
STR, INT = {"type": "string"}, {"type": "integer"}


# --- Smart home -------------------------------------------------------------
COLOR_NAMES = {"red": "#ff2a1a", "orange": "#ff8a00", "yellow": "#ffd400", "green": "#2bd94a", "blue": "#1f5bff",
               "purple": "#8a2be2", "pink": "#ff5fa2", "cyan": "#00d5ff", "teal": "#14b8a6", "magenta": "#ff00c8",
               "white": "#ffffff"}
WHITE_NAMES = {"warm white": 2700, "warm": 2700, "cool white": 5000, "cool": 5000, "daylight": 6500}
CONTROL_KEYS = ("power", "brightness", "color", "color_temp", "target_temp", "mode", "lock", "position", "cover", "fan_speed")


def _names(devs: list[dict]) -> str:
    names = [d["name"] for d in devs]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


async def _control_device(core, p, a):
    from .home import HomeError
    home = core.modules.get("home")
    if home is None:
        return {"error": "Smart home isn't running."}
    changes = {k: a[k] for k in CONTROL_KEYS if a.get(k) is not None}
    if isinstance(changes.get("color"), str) and not changes["color"].startswith("#"):
        name = changes.pop("color").lower()
        if name in WHITE_NAMES:
            changes["color_temp"] = WHITE_NAMES[name]
        elif name in COLOR_NAMES:
            changes["color"] = COLOR_NAMES[name]
        else:
            return {"error": f"I don't know the colour {name}."}
    if changes.get("lock") == "unlocked":
        return {"error": "For safety I can't unlock doors by voice. Open the lock in Home and enter your PIN."}
    if not changes:
        return {"error": "What should I change?"}
    devs = home.resolve(a.get("target", ""))
    if not devs:
        return {"error": f"I couldn't find “{a.get('target', '')}”. Check the name in Home."}
    done, failed, unsupported = [], [], []
    for d in devs:
        ch = dict(changes)
        if "brightness" in ch and "brightness" not in d["caps"]:      # "set the blinds to 40%"
            for alt in ("position", "fan_speed"):
                if alt in d["caps"]:
                    ch[alt] = ch.pop("brightness")
                    break
        ch = {k: v for k, v in ch.items() if k in d["caps"]}
        if not ch:
            unsupported.append(d)
            continue
        try:
            await home.set(p, d["id"], ch)
            done.append(d)
        except HomeError as e:
            failed.append(f"{d['name']}: {e}")
    if not done and not failed:
        return {"error": f"{_names(unsupported)} can't do that."}
    say = []
    if done:
        what = ("on" if changes.get("power") else "off") if set(changes) == {"power"} else None
        if what:
            say.append(f"Turned {what} {_names(done)}.")
        elif changes.get("lock") == "locked":
            say.append(f"Locking {_names(done)}.")
        elif "cover" in changes:
            verb = {"open": "Opening", "close": "Closing"}.get(changes["cover"], "Stopping")
            say.append(f"{verb} {_names(done)}.")
        elif "target_temp" in changes:
            say.append(f"Set {_names(done)} to {changes['target_temp']:g}°.")
        else:
            say.append(f"Done: {_names(done)}.")
    if failed:
        say.append("Couldn't change " + "; ".join(failed) + ".")
    return {"say": " ".join(say), "devices": [d["id"] for d in done]}


def _describe(d: dict) -> str:
    st, bits = d["state"], []
    if not d["available"]:
        return f"{d['name']}: offline"
    if "lock" in st:
        bits.append(st["lock"])
    if "power" in st and "lock" not in st:
        bits.append("on" if st["power"] else "off")
    if st.get("power") and "brightness" in st:
        bits.append(f"{st['brightness']}%")
    if "position" in st:
        bits.append("closed" if st["position"] == 0 else "open" if st["position"] == 100 else f"{st['position']}% open")
    if "contact" in st:
        bits.append("open" if st["contact"] else "closed")
    if "temperature" in st:
        bits.append(f"{st['temperature']}°")
    if "target_temp" in st:
        bits.append(f"set to {st['target_temp']}°")
    if "humidity" in st:
        bits.append(f"{st['humidity']}% humidity")
    if "motion" in st:
        bits.append("motion" if st["motion"] else "no motion")
    if "connected" in st:
        bits.append("connected" if st["connected"] else "not connected")
    return f"{d['name']}: " + (", ".join(bits) or "no readings yet")


async def _device_status(core, p, a):
    home = core.modules.get("home")
    if home is None:
        return {"error": "Smart home isn't running."}
    devs = home.resolve(a["target"]) if a.get("target") else home.devices()
    if a.get("room"):
        devs = [d for d in home.devices() if (d["room"] or "").lower() == a["room"].lower()]
    if not devs:
        return {"error": f"I couldn't find “{a.get('target') or a.get('room') or 'any devices'}”."}
    want = a.get("reading")
    if want:
        hits = [d for d in devs if want in d["state"]]
        if hits:
            unit = {"temperature": "°", "humidity": "%"}.get(want, "")
            return {"say": "; ".join(f"{d['name']}: {d['state'][want]}{unit}" for d in hits[:6]) + "."}
    return {"say": "\n".join(_describe(d) for d in devs[:12])}


async def _activate_scene(core, p, a):
    from .home import HomeError
    home = core.modules.get("home")
    q = a.get("name", "").lower().strip()
    scenes = home.scenes() if home else []
    match = [s for s in scenes if s["name"].lower() == q] or [s for s in scenes if q and q in s["name"].lower()]
    if not match:
        names = ", ".join(s["name"] for s in scenes) or "none yet"
        return {"error": f"There's no scene called “{a.get('name', '')}”. Scenes: {names}."}
    try:
        out = await home.activate_scene(p, match[0]["id"])
    except HomeError as e:
        return {"error": str(e)}
    msg = f"{match[0]['name']} is on."
    if out["errors"]:
        msg += " Some devices didn't respond: " + "; ".join(out["errors"][:3])
    return {"say": msg}


async def _home_report(core, p, a):
    return {"say": core.modules["live"].report(p.can("home:locks"))["say"]}


async def _open_live_home(core, p, a):
    from .live import LiveError
    try:
        core.modules["live"].open(p)
    except LiveError as e:
        return {"error": str(e)}
    return {"say": "Opening Live Home."}


async def _set_house_mode(core, p, a):
    from .live import LiveError
    try:
        mode = core.modules["live"].set_mode(a["mode"], p)["mode"]
    except LiveError as e:
        return {"error": str(e)}
    return {"say": {"away": "The house is set to Away. You have a minute to leave; after that I'll tell you if anyone moves or a door opens.",
                    "night": "Good night. I'll tell you if a door opens.", "home": "Welcome back. The house is set to Home."}[mode]}

TOOLS: list[Tool] = [
    Tool("create_task", "Add a task to the household to-do list.",
         S({"title": STR, "due_date": {"type": "string", "description": "YYYY-MM-DD, optional"}}, ["title"]),
         "pim:write", _create_task),
    Tool("list_tasks", "List open tasks with their ids.", S({}), "pim:read", _list_tasks),
    Tool("complete_task", "Mark a task done by id.", S({"id": INT}, ["id"]), "pim:write", _complete_task),
    Tool("delete_task", "Delete a task by id. Needs the user's confirmation.", S({"id": INT}, ["id"]),
         "pim:write", _delete_task, sensitive=True, summary=lambda a: f"Delete task #{a.get('id')}"),
    Tool("create_note", "Save a note.", S({"title": STR, "body": STR}), "pim:write", _create_note),
    Tool("list_notes", "List recent notes with ids.", S({}), "pim:read", _list_notes),
    Tool("delete_note", "Delete a note by id. Needs the user's confirmation.", S({"id": INT}, ["id"]),
         "pim:write", _delete_note, sensitive=True, summary=lambda a: f"Delete note #{a.get('id')}"),
    Tool("create_event", "Add a calendar event. Times are local ISO 8601, e.g. 2026-12-20T15:00.",
         S({"title": STR, "starts_at": STR, "ends_at": STR, "all_day": {"type": "boolean"}, "location": STR},
           ["title", "starts_at"]), "pim:write", _create_event),
    Tool("list_events", "List calendar events between two local ISO times (default: today).",
         S({"start": STR, "end": STR}), "pim:read", _list_events),
    Tool("set_timer", "Start a countdown timer.", S({"seconds": INT, "label": STR}, ["seconds"]),
         "pim:write", _set_timer),
    Tool("set_alarm", "Set an alarm at HH:MM (24-hour, next occurrence) or a local ISO time.",
         S({"at": STR, "label": STR}, ["at"]), "pim:write", _set_alarm),
    Tool("get_weather", "Current weather and short forecast for the home location.", S({}),
         "weather:read", _weather),
    Tool("media_control", "Control what's playing (podcasts, Spotify, Apple Music or YouTube in Chrome).",
         S({"action": {"type": "string", "enum": ["play", "pause", "toggle", "next", "previous", "stop"]}}, ["action"]),
         "pim:read", _media_control),
    Tool("open_media_app", "Open Spotify, Apple Music, YouTube or Google Chrome on the screen.",
         S({"app": {"type": "string", "enum": ["spotify", "apple-music", "youtube", "chrome"]}}, ["app"]),
         "apps:launch", _open_app),
    Tool("play_podcast", "Play the latest episode of a subscribed podcast.",
         S({"query": {"type": "string", "description": "Part of the show's name"}}, ["query"]), "pim:read", _play_podcast),
    Tool("control_device", "Control smart-home devices by name or room ('kitchen lights', 'bedroom'). "
         "Set only the fields to change. Unlocking isn't possible by voice.",
         S({"target": {"type": "string", "description": "Device name, room, or room + kind e.g. 'living room lights'"},
            "power": {"type": "boolean"}, "brightness": {"type": "integer", "minimum": 0, "maximum": 100},
            "color": {"type": "string", "description": "#rrggbb or a colour name, or 'warm white'/'cool white'"},
            "color_temp": {"type": "integer", "description": "kelvin, 2200-6500"},
            "target_temp": {"type": "number", "description": "°C"},
            "mode": {"type": "string", "enum": ["off", "heat", "cool", "auto"]},
            "lock": {"type": "string", "enum": ["locked"]},
            "position": {"type": "integer", "minimum": 0, "maximum": 100, "description": "blinds: 100 = open"},
            "cover": {"type": "string", "enum": ["open", "close", "stop"]},
            "fan_speed": {"type": "integer", "minimum": 0, "maximum": 100}}, ["target"]),
         "home:control", _control_device),
    Tool("device_status", "Read smart-home devices: whether they're on, locked, open, temperatures and other sensors.",
         S({"target": STR, "room": STR, "reading": {"type": "string", "enum": ["temperature", "humidity", "battery", "power_w", "co2"]}}),
         "home:read", _device_status),
    Tool("activate_scene", "Turn on a saved smart-home scene by name.", S({"name": STR}, ["name"]),
         "home:control", _activate_scene),
    Tool("home_report", "Sum up the house right now: people moving about, lights, locks, temperature, anything that needs attention.",
         S({}), "home:read", _home_report),
    Tool("open_live_home", "Open Live Home on the screen: the live 3D view of the house with devices, people and cameras.",
         S({}), "home:read", _open_live_home),
    Tool("set_house_mode", "Set the house to home, night (alerts about doors) or away (alerts about doors, movement and people).",
         S({"mode": {"type": "string", "enum": ["home", "night", "away"]}}, ["mode"]), "home:locks", _set_house_mode),
    Tool("build_extension", "Write a new CLOAK feature (dashboard widget and/or small backend) that the owner "
         "asked for. It is only proposed: the owner reviews and installs it with their PIN.",
         S({"request": {"type": "string", "description": "What the feature should do, in detail"}}, ["request"]),
         "system:admin", _build_extension),
]
TOOLS_BY_NAME = {t.name: t for t in TOOLS}


# ---------------------------------------------------------------------------
# Local intent parser (offline, no AI provider needed)
# ---------------------------------------------------------------------------
NUM_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
             "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
             "forty-five": 45, "sixty": 60, "ninety": 90}
UNIT_SECONDS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _num(s: str) -> int | None:
    s = s.lower()
    return int(s) if s.isdigit() else NUM_WORDS.get(s)


def _clock(h: str, m: str | None, ampm: str | None) -> tuple[int, int] | None:
    hour, minute = int(h), int(m or 0)
    if ampm:
        ampm = ampm.lower().replace(".", "")
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if ampm.startswith("p") else 0)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def _day(word: str | None, today: date) -> date:
    if not word or word == "today":
        return today
    if word == "tomorrow":
        return today + timedelta(days=1)
    days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    if word in days:
        ahead = (days.index(word) - today.weekday()) % 7 or 7
        return today + timedelta(days=ahead)
    return date.fromisoformat(word)


TIME_RE = r"(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?"
DAY_RE = r"(today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|\d{4}-\d{2}-\d{2})"


def parse_local(text: str, now: datetime | None = None) -> tuple[str, dict] | None:
    """Return (tool name, arguments) for a routine command, or None."""
    now = now or datetime.now()
    t = text.strip().rstrip(".!?").strip()
    low = t.lower()

    m = re.match(r"^(?:set|start)?\s*(?:a|an)?\s*timer\s+(?:for\s+)?(\w+)\s+(second|sec|minute|min|hour|hr)s?(?:\s+(?:for|called|named)\s+(.+))?$", low) \
        or re.match(r"^(?:set|start)?\s*(?:a|an)?\s*(\w+)[ -](second|sec|minute|min|hour|hr)s?\s+timer(?:\s+(?:for|called|named)\s+(.+))?$", low)
    if m:
        n = _num(m.group(1))
        if n:
            label = t[m.start(3):m.end(3)] if m.group(3) else ""
            return "set_timer", {"seconds": n * UNIT_SECONDS[m.group(2)], "label": label}

    m = re.match(rf"^(?:set\s+(?:an?\s+)?alarm|wake me(?: up)?)\s+(?:for|at)\s+{TIME_RE}$", low)
    if m:
        hm = _clock(m.group(1), m.group(2), m.group(3))
        if hm:
            return "set_alarm", {"at": f"{hm[0]:02d}:{hm[1]:02d}"}

    m = re.match(r"^(?:add|create|new)\s+(?:a\s+)?task\s*(?:to\s+|:\s*)?(.+)$", low) \
        or re.match(r"^remind me to\s+(.+)$", low) \
        or re.match(r"^add\s+(.+?)\s+to\s+(?:my|the)\s+(?:to-?do|task)s?(?:\s+list)?$", low)
    if m:
        return "create_task", {"title": _cap(t[m.start(1):m.end(1)].strip())}

    m = re.match(r"^(?:(?:take|make|create|add)\s+a\s+note|note)\s*[:,-]?\s*(.+)$", low)
    if m:
        body = t[m.start(1):m.end(1)].strip()
        return "create_note", {"title": body[:60], "body": body if len(body) > 60 else ""}

    m = re.match(rf"^(?:schedule|add(?: an?)? event|add)\s+(.+?)\s+{DAY_RE}\s+at\s+{TIME_RE}$", low)
    if m:
        hm = _clock(m.group(3), m.group(4), m.group(5))
        if hm:
            d = _day(m.group(2), now.date())
            start = datetime.combine(d, datetime.min.time()).replace(hour=hm[0], minute=hm[1])
            return "create_event", {"title": _cap(t[m.start(1):m.end(1)].strip()),
                                    "starts_at": start.isoformat(timespec="minutes")}

    m = re.match(rf"^what(?:'s| is)\s+on\s+(?:my|the)\s+(?:calendar|schedule)(?:\s+{DAY_RE})?$", low) \
        or re.match(rf"^what(?:'s| is| do i have)\s+(?:happening\s+)?{DAY_RE}$", low)
    if m:
        d = _day(m.group(1), now.date())
        start = datetime.combine(d, datetime.min.time())
        return "list_events", {"start": start.isoformat(), "end": (start + timedelta(days=1)).isoformat()}

    if re.match(r"^(?:what are my tasks|what(?:'s| is) on my (?:to-?do|task) list|(?:show|list) (?:my )?tasks)$", low):
        return "list_tasks", {}

    if re.match(r"^(?:what(?:'s| is) the weather(?: like)?(?: today)?|weather|how(?:'s| is) the weather)$", low):
        return "get_weather", {}

    if re.match(r"^(?:pause|stop)(?: the)?(?: music| playback| podcast)?$", low):
        return "media_control", {"action": "pause"}
    if re.match(r"^(?:play|resume|continue)(?: the)?(?: music| playback)?$", low):
        return "media_control", {"action": "play"}
    if re.match(r"^(?:next|skip)(?: (?:track|song|episode|this))?$", low):
        return "media_control", {"action": "next"}
    if re.match(r"^(?:previous|go back)(?: (?:track|song))?$", low):
        return "media_control", {"action": "previous"}
    m = re.match(r"^open (spotify|youtube|apple music|google chrome|chrome)$", low)
    if m:
        return "open_media_app", {"app": {"apple music": "apple-music", "google chrome": "chrome"}.get(m.group(1), m.group(1))}
    m = re.match(r"^play (?:the latest (?:episode )?of )?(.+?) podcast$", low) or re.match(r"^play the latest episode of (.+)$", low)
    if m:
        return "play_podcast", {"query": t[m.start(1):m.end(1)]}
    # --- smart home ---
    if re.match(r"^(?:give me |read me |what(?:'s| is) )?(?:my |the |a )?(?:home|house) (?:report|status)$|^what(?:'s| is) (?:going on|happening) (?:at|in|around) (?:my |the )?(?:home|house)$", low):
        return "home_report", {}
    if re.match(r"^(?:open|show(?: me)?|pull up|bring up|go to)\s+(?:up\s+)?(?:my |the )?(?:live (?:home|house|view|home dashboard|dashboard)|home dashboard|god'?s'?[- ]eye(?:s)?(?: view)?|3d (?:home|house|view)|(?:home|house) (?:view|overview|map))$|^(?:live home|god'?s'?[- ]eye(?:s)?(?: view)?)$", low):
        return "open_live_home", {}
    m = re.match(r"^(?:set|put|switch) (?:the )?(?:house|home) (?:to|in|into) (home|night|away)(?: mode)?$", low)
    if m:
        return "set_house_mode", {"mode": m.group(1)}
    m = re.match(r"^(?:turn|switch|put)\s+(on|off)\s+(?:the\s+)?(.+)$", low)
    if m:
        return "control_device", {"target": m.group(2), "power": m.group(1) == "on"}
    m = re.match(r"^(?:turn|switch)\s+(?:the\s+)?(.+?)\s+(on|off)$", low)
    if m:
        return "control_device", {"target": m.group(1), "power": m.group(2) == "on"}
    m = re.match(r"^(?:set|dim|turn(?: up| down)?|brighten)\s+(?:the\s+)?(.+?)\s+to\s+(\d{1,3})\s*(?:%|percent)$", low)
    if m:
        return "control_device", {"target": m.group(1), "brightness": min(int(m.group(2)), 100)}
    m = re.match(r"^(?:set|turn(?: up| down)?)\s+(?:the\s+)?(.+?)\s+to\s+(\d{1,2}(?:\.5)?)\s*(degrees|°c?|c)?$", low)
    if m and (m.group(3) or re.search(r"therm|heat|temp", m.group(1))):
        target = m.group(1)
        return "control_device", {"target": "thermostat" if target in ("heating", "heat", "temperature") else target,
                                  "target_temp": float(m.group(2))}
    colors = "|".join(sorted(list(COLOR_NAMES) + list(WHITE_NAMES), key=len, reverse=True))
    m = re.match(rf"^(?:make|turn|set|change)\s+(?:the\s+)?(.+?)\s+(?:to\s+)?({colors})$", low)
    if m:
        return "control_device", {"target": m.group(1), "color": m.group(2)}
    m = re.match(r"^(lock|unlock)\s+(?:the\s+)?(.+)$", low)
    if m:
        return "control_device", {"target": m.group(2), "lock": "locked" if m.group(1) == "lock" else "unlocked"}
    m = re.match(r"^(open|close)\s+(?:the\s+)?(.*\b(?:blinds?|shades?|curtains?|garage(?: door)?|covers?)\b.*)$", low)
    if m:
        return "control_device", {"target": m.group(2), "cover": "open" if m.group(1) == "open" else "close"}
    m = re.match(r"^(?:(?:activate|run|start|set)\s+)?(?:the\s+)?(.+?)\s+scene$", low) \
        or re.match(r"^(?:scene|activate scene)\s+(.+)$", low)
    if m:
        return "activate_scene", {"name": m.group(1)}
    m = re.match(r"^what(?:'s| is)\s+the\s+(temperature|humidity)\s+(?:in|of)\s+(?:the\s+)?(.+)$", low)
    if m:
        return "device_status", {"target": m.group(2), "reading": m.group(1)}
    m = re.match(r"^(?:is|are)\s+(?:the\s+)?(.+?)\s+(?:locked|unlocked|on|off|open|closed)$", low)
    if m:
        return "device_status", {"target": m.group(1)}
    if re.match(r"^(?:(?:show|list) (?:my )?devices|device status)$", low):
        return "device_status", {}
    return None


def _fmt_time(iso: str, clock24: bool) -> str:
    dt = datetime.fromisoformat(iso)
    return dt.strftime("%H:%M") if clock24 else dt.strftime("%-I:%M %p").replace(":00 ", " ")


def local_reply(tool: str, args: dict, result: Any, clock24: bool) -> str:
    if isinstance(result, dict) and result.get("error"):
        return result["error"]
    if tool == "set_timer":
        s = args["seconds"]
        span = f"{s // 3600} hour" if s % 3600 == 0 else f"{s // 60} minute" if s % 60 == 0 else f"{s} second"
        n = int(span.split()[0])
        return f"Timer set for {span}{'s' if n != 1 else ''}" + (f" ({args['label']})." if args.get("label") else ".")
    if tool == "set_alarm":
        return f"Alarm set for {_fmt_time(result['fires_at'], clock24)}."
    if tool == "create_task":
        return f"Added “{result['title']}” to your tasks."
    if tool == "create_note":
        return "Saved that note."
    if tool == "create_event":
        when = datetime.fromisoformat(result["starts_at"])
        day = "today" if when.date() == date.today() else "tomorrow" if when.date() == date.today() + timedelta(days=1) else when.strftime("%A %-d %B")
        return f"Added “{result['title']}” {day} at {_fmt_time(result['starts_at'], clock24)}."
    if tool == "list_events":
        if not result:
            return "Nothing on the calendar."
        items = [f"{'All day' if e['all_day'] else _fmt_time(e['starts_at'], clock24)}: {e['title']}" for e in result]
        return "Here's what's on:\n" + "\n".join(items)
    if tool == "list_tasks":
        if not result:
            return "No open tasks."
        return f"You have {len(result)} open task{'s' if len(result) != 1 else ''}:\n" + "\n".join(f"• {x['title']}" for x in result[:10])
    if tool == "media_control":
        return {"pause": "Paused.", "play": "Playing.", "next": "Skipping ahead.", "previous": "Going back."}.get(args["action"], "Done.")
    if tool == "open_media_app":
        return f"Opening {({'apple-music': 'Apple Music', 'chrome': 'Google Chrome', 'youtube': 'YouTube', 'spotify': 'Spotify'})[args['app']]}."
    if tool == "play_podcast":
        return f"Playing {result['title']} from {result['artist']}."
    if isinstance(result, dict) and "say" in result:
        return result["say"]
    if tool == "get_weather":
        c, u = result["current"], result["unit"]
        today = result["today"][0] if result["today"] else None
        line = f"{result['location']}: {round(c['temperature'])}{u} and {c['condition'].lower()}."
        if today:
            line += f" High {round(today['high'])}{u}, low {round(today['low'])}{u}."
        if result.get("stale"):
            line += " (This is the last forecast received; the weather service can't be reached right now.)"
        return line
    return "Done."


# ---------------------------------------------------------------------------
# AI providers
#
# Every provider turns one conversation into rounds of (text, tool calls). The
# Assistant runs the tools and hands the results back, so tool execution,
# permissions and confirmations are identical for on-device and cloud models.
# ---------------------------------------------------------------------------
class ProviderError(Exception):
    pass


class ModelUnavailable(ProviderError):
    """This particular model can't answer; another one might."""


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict
    error: str | None = None   # set when the model produced arguments we can't parse


def clean_key(text: str) -> str:
    """A pasted key without the spaces, line breaks and invisible characters that come along."""
    return "".join(c for c in text if c.isascii() and c.isprintable() and not c.isspace()).strip("\"'`")


def key_hint(key: str) -> str:
    """Enough to recognise a key by, never enough to use it: sk-ant-api03-…wXyZ."""
    m = re.match(r"sk-ant-[a-z0-9]{2,8}-", key)
    return f"{m.group(0) if m else key[:3]}…{key[-4:]} ({len(key)} characters)"


def key_advice(key: str) -> str:
    if key.startswith("sk-ant-admin"):
        return "That's an Admin key. It manages an account but can't talk to Claude: make a normal API key."
    if key.startswith(("sk-ant-oat", "sk-ant-ort")):
        return "That's a sign-in token, not an API key."
    if not key.startswith("sk-ant-"):
        return "Claude keys start with sk-ant-, and this one doesn't."
    return (f"Anthropic doesn't know the key CLOAK received: {key_hint(key)}. Compare it with yours: the eye button shows what was entered. "
            "If it's the same, it has expired, or was switched off or deleted.")


def claude_headers(key: str, workspace: str = "") -> dict[str, str]:
    h = {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
    return {**h, "anthropic-workspace-id": workspace} if workspace else h


@dataclass
class KeyResult:
    ok: bool | None                  # None: couldn't be checked just now
    reason: str = ""
    needs_workspace: bool = False

    def as_dict(self) -> dict:
        return {"verified": self.ok, "reason": self.reason, "needs_workspace": self.needs_workspace}


class AnthropicProvider:
    """Claude via the Anthropic Messages API (cloud)."""

    URL = "https://api.anthropic.com/v1/messages"
    kind = "cloud"

    def __init__(self, http: httpx.AsyncClient, api_key: str, model: str, workspace: str = ""):
        self.http, self.api_key, self.model, self.workspace = http, api_key, model, workspace

    @property
    def label(self) -> str:
        return MODEL_NAMES.get(self.model, "Claude")

    def begin(self, system: str, history: list[dict], text: str) -> dict:
        return {"system": system, "messages": [*history, {"role": "user", "content": text}]}

    async def complete(self, conv: dict, tools: list[Tool], max_tokens: int = 4096) -> tuple[str, list[ToolCall]]:
        try:
            r = await self.http.post(
                self.URL,
                headers=claude_headers(self.api_key, self.workspace),
                json={"model": self.model, "max_tokens": max_tokens, "system": conv["system"], "messages": conv["messages"],
                      "tools": [{"name": t.name, "description": t.description, "input_schema": t.schema} for t in tools]},
                timeout=90 if max_tokens <= 4096 else 300,
            )
        except httpx.HTTPError as e:
            raise ProviderError(f"The AI service could not be reached ({type(e).__name__})") from e
        if r.status_code == 401:
            raise ProviderError("Anthropic doesn't accept the saved key any more. Open Settings › Assistant and tap Test to see why.")
        if r.status_code in (404, 529):      # this model isn't offered to the account, or is swamped
            raise ModelUnavailable(f"{self.label} isn't available right now")
        if r.status_code >= 400:
            try:
                msg = r.json().get("error", {}).get("message", "")
            except ValueError:
                msg = ""
            raise ProviderError(f"The AI provider returned an error ({r.status_code}) {msg}".strip())
        content = r.json().get("content", [])
        calls = [ToolCall(c["id"], c["name"], c.get("input") or {}) for c in content if c.get("type") == "tool_use"]
        if calls:
            conv["messages"].append({"role": "assistant", "content": content})
        text = "".join(c.get("text", "") for c in content if c.get("type") == "text").strip()
        return text, calls

    def add_results(self, conv: dict, results: list[tuple[ToolCall, dict]]) -> None:
        conv["messages"].append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c.id, "content": _json(out), "is_error": "error" in out}
            for c, out in results]})


THINK_RE = re.compile(r"<think>.*?</think>", re.S)


class LocalProvider:
    """An on-device model behind an OpenAI-compatible chat API.

    Works with llama.cpp's ``llama-server`` (what CLOAK installs, see os/local-ai/)
    and with Ollama. Nothing leaves the home network: the URL is restricted to the
    device itself or a private address.
    """

    kind = "local"
    label = "On this device"

    def __init__(self, http: httpx.AsyncClient, base_url: str, model: str, patience: int = 180):
        self.http, self.base, self.model, self.patience = http, base_url.rstrip("/"), model, patience

    def begin(self, system: str, history: list[dict], text: str) -> dict:
        return {"messages": [{"role": "system", "content": system}, *history, {"role": "user", "content": text}]}

    async def complete(self, conv: dict, tools: list[Tool], max_tokens: int = 512) -> tuple[str, list[ToolCall]]:
        body = {
            "model": self.model,
            "messages": conv["messages"],
            "tools": [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                         "parameters": t.schema}} for t in tools],
            "temperature": 0.3,
            "max_tokens": max_tokens,
            # Qwen3 and similar: answer directly instead of "thinking" first, which is
            # several times slower on a Raspberry Pi. Servers that don't know it ignore it.
            "chat_template_kwargs": {"enable_thinking": False},
        }
        try:
            r = await self.http.post(f"{self.base}/chat/completions", json=body, timeout=self.patience if max_tokens <= 512 else 900)
        except httpx.HTTPError as e:
            raise ProviderError("The on-device AI isn't running. Check Settings › Assistant.") from e
        if r.status_code >= 400:
            raise ProviderError(f"The on-device AI returned an error ({r.status_code}).")
        try:
            msg = r.json()["choices"][0]["message"]
        except (ValueError, KeyError, IndexError) as e:
            raise ProviderError("The on-device AI sent a reply CLOAK couldn't read.") from e
        text = THINK_RE.sub("", msg.get("content") or "").strip()
        calls = []
        for i, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function") or {}
            raw = fn.get("arguments") or "{}"
            try:
                args = raw if isinstance(raw, dict) else json.loads(raw)
                err = None if isinstance(args, dict) else "arguments were not an object"
            except json.JSONDecodeError:
                args, err = {}, "arguments were not valid JSON"
            calls.append(ToolCall(tc.get("id") or f"call_{i}", fn.get("name", ""), args if isinstance(args, dict) else {}, err))
        if calls:
            conv["messages"].append({"role": "assistant", "content": msg.get("content") or "",
                                     "tool_calls": msg.get("tool_calls")})
        return text, calls

    def add_results(self, conv: dict, results: list[tuple[ToolCall, dict]]) -> None:
        for c, out in results:
            conv["messages"].append({"role": "tool", "tool_call_id": c.id, "content": _json(out)})

    async def status(self) -> dict:
        try:
            r = await self.http.get(f"{self.base}/models", timeout=5)
            r.raise_for_status()
            models = [m.get("id") for m in r.json().get("data", [])]
            return {"running": True, "models": models}
        except (httpx.HTTPError, ValueError):
            return {"running": False, "models": []}


SYSTEM_PROMPT = """You are CLOAK, the assistant built into a household's CLOAK home hub.
You are talking with {name}. It is {now} local time.
Be brief and warm: answers are read on a 10-inch screen, so use at most a few short sentences.
Use the tools to read or change calendars, tasks, notes, timers and alarms. Never claim you did something
unless a tool result confirms it. If a tool reports a permission problem, say so plainly.
For deletions, call the tool; the user will be asked to confirm on screen."""


# ---------------------------------------------------------------------------
# Choosing who answers
# ---------------------------------------------------------------------------
# Offered to a model when a more capable one can take over. The models judge this well;
# difficulty() only spots requests where asking the small one first would waste time.
HAND_OVER = Tool("hand_over", "Pass this request to a more capable AI. Use it, instead of guessing, when the "
                 "request needs knowledge you aren't sure of, careful reasoning or maths, or long writing or code. "
                 "Don't use it for tasks, notes, timers, calendars, weather or smart-home devices.",
                 S({"reason": STR}), "assistant:use", None)

HARD_RE = [re.compile(x, re.I) for x in (
    r"\b(write|draft|compose|rewrite)\b.{0,40}\b(essay|report|article|story|speech|letter|email|cv|resume|code|script|program|function)\b",
    r"\b(code|script|python|javascript|sql|regex|debug|compile|stack trace|algorithm)\b",
    r"\b(explain|analy[sz]e|evaluate|compare|summari[sz]e)\b.{0,60}\b(detail|depth|difference|pros and cons|step by step|versus|vs)\b",
    r"\b(plan|design|itinerary|strategy|budget)\b.{0,60}\b(week|month|trip|holiday|vacation|business|project|garden|renovation|meals?)\b",
    r"\b(calculate|solve|prove|derive|integral|equation|probability|mortgage|interest rate)\b",
    r"\b(legal|contract|tax|medical|symptoms?|diagnos\w+|medication|dose)\b",
)]
VERY_HARD_RE = re.compile(r"\b(prove|derive|proof|in[- ]depth|architecture|optimi[sz]e|research|think (hard|carefully)|comprehensive|thorough)\b", re.I)
GAVE_UP_RE = re.compile(r"\b(i(?:'m| am) (?:not sure|not able|unable|sorry,? but)|i (?:don't|do not|can't|cannot|can not) "
                        r"(?:know|help|answer|provide|access|have (?:access|enough|(?:(?:the|any|that|specific|real-time|up-to-date|current|details?) )*"
                        r"(?:information|info|details?|data)))|as an ai|(?:let me|i'll|i will) (?:check|look (?:that|it|this) up|find out)"
                        r"|(?:consult|check with|speak (?:to|with)) (?:a|an|your)\b.{0,30}\b(?:professional|expert|lawyer|doctor|accountant|advis[oe]r))\b", re.I)


def difficulty(text: str) -> int:
    """0: everyday, 1: takes some thought, 2: hard. Cheap and approximate on purpose."""
    words = len(text.split())
    signs = sum(1 for r in HARD_RE if r.search(text)) + (words > 60) + (text.count("?") > 2)
    if words > 220 or (signs and VERY_HARD_RE.search(text)) or signs >= 3:
        return 2
    return 1 if signs else 0


# ---------------------------------------------------------------------------
# The assistant
# ---------------------------------------------------------------------------
class Assistant:
    def __init__(self, core: Core):
        self.core = core
        self.history: dict[int, list[dict]] = {}
        self.pending: dict[str, dict] = {}

    def _local(self, patience: int = 180) -> LocalProvider:
        s = self.core.modules["settings"]
        return LocalProvider(self.core.http, s.get("assistant.local_url"), s.get("assistant.local_model"), patience)

    def _cloud(self, level: int = 0) -> list[AnthropicProvider]:
        """Claude models to try, in order: the one that suits the request, then bigger ones."""
        if self.core.config.offline:
            return []
        key = self.core.vault.get(VAULT_KEY)
        if not key:
            return []
        chosen = self.core.modules["settings"].get("assistant.model")
        ids = [chosen] if chosen != "auto" else [m for m, _ in MODELS[level:]]
        return [AnthropicProvider(self.core.http, key, m, self.core.vault.get(WORKSPACE) or "") for m in ids]

    def chain(self, text: str) -> list:
        """Who should try this request, in order. Each one may hand over to the next."""
        choice = self.core.modules["settings"].get("assistant.provider")
        level = difficulty(text)
        if choice == "local":
            return [self._local()]
        cloud = self._cloud(level) if choice in ("anthropic", "both") else []
        if choice != "both":
            return cloud
        if not cloud:
            return [self._local()]
        return cloud if level else [self._local(LOCAL_PATIENCE), *cloud]

    def provider(self):
        """One provider for work that isn't a conversation, like writing an extension: the best available."""
        choice = self.core.modules["settings"].get("assistant.provider")
        cloud = self._cloud() if choice in ("anthropic", "both") else []
        if cloud:
            p = cloud[0]
            if self.core.modules["settings"].get("assistant.model") == "auto":
                p.model = CODING_MODEL
            return p
        return self._local() if choice in ("local", "both") else None

    # ---- the Claude key -----------------------------------------------------
    async def try_key(self, key: str, workspace: str = "") -> KeyResult:
        """Send Claude one tiny message, the way a real question goes, and say what came back.
        It costs far less than a cent, and unlike listing models it also notices a missing
        workspace, no credit, or a role that isn't allowed to use Claude."""
        for model, _ in MODELS:
            try:
                r = await self.core.http.post(AnthropicProvider.URL, timeout=30, headers=claude_headers(key, workspace),
                                              json={"model": model, "max_tokens": 1, "messages": [{"role": "user", "content": "Hi"}]})
            except httpx.HTTPError:
                return KeyResult(None, "CLOAK couldn't reach Anthropic to check it. Is it online?")
            if r.status_code != 404 or "orkspace" in r.text:
                break                            # 404: this model isn't offered to the account, so try the next
        if r.status_code == 200:
            return KeyResult(True)
        try:
            said = str(r.json()["error"]["message"])[:300]
        except (ValueError, KeyError, TypeError):
            said = ""
        log.warning("Claude key check: %s %s", r.status_code, said)      # never holds the key
        answer = f" Anthropic's answer: “{said}” ({r.status_code})" if said else f" Anthropic answered with error {r.status_code}."
        if "workspace" in said.lower():
            return KeyResult(False, "This key works in several workspaces, so CLOAK also needs to know which one. "
                             "Enter the workspace ID, or make a key for one workspace." + answer, needs_workspace=True)
        if r.status_code == 401:
            return KeyResult(False, key_advice(key) + answer)
        if r.status_code == 403:
            return KeyResult(False, "Anthropic knows this key but doesn't let it use Claude." + answer)
        if r.status_code in (429, 529):
            return KeyResult(True)               # busy, but it knows the key
        if r.status_code == 400:
            return KeyResult(True, "The key is right, but Claude can't answer with it yet." + answer)
        return KeyResult(None, "Anthropic has a problem right now, so CLOAK couldn't check the key." + answer)

    async def take_incoming_key(self) -> str:
        """Load a key that cloak-keydrop found on the USB stick. Returns none|wait|ok|bad."""
        f = self.core.config.data_dir / INCOMING_KEY
        try:
            raw = f.read_bytes()
        except OSError:
            return "none"
        text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "ignore")
        m = KEY_RE.search(text)
        got = await self.try_key(m.group(0)) if m else KeyResult(False, "The file doesn't hold a key that starts with sk-ant-.")
        if got.ok is None:
            return "wait"                    # no internet yet: try again shortly
        f.unlink(missing_ok=True)
        notify = self.core.modules["notify"]
        if not got.ok:
            notify.create("assistant", "That Claude key doesn't work",
                          "The key from the USB stick wasn't saved. " + got.reason +
                          (" You can do that in Settings › Assistant." if got.needs_workspace else ""), "high")
            return "bad"
        self.core.vault.put(VAULT_KEY, m.group(0))
        self.core.vault.delete(WORKSPACE)
        s = self.core.modules["settings"]
        if s.get("assistant.provider") in ("none", "local"):
            s.store("assistant.provider", "both")
        notify.create("assistant", "Claude is connected", "Your key works and is saved encrypted on this device. "
                      "CLOAK answers simple things itself and uses Claude for the rest. Change this in Settings › Assistant.")
        return "ok"

    async def run(self) -> None:
        while True:
            try:
                await self.take_incoming_key()
            except Exception:  # noqa: BLE001 - a bad file must not stop the loop
                log.exception("incoming key")
            await asyncio.sleep(20)

    async def run_tool(self, p: Principal, name: str, args: dict, allow_sensitive: bool = False) -> dict:
        tool = TOOLS_BY_NAME.get(name)
        if tool is None:
            return {"error": f"Unknown tool {name}"}
        if not p.can(tool.scope):
            return {"error": f"{p.name} doesn't have permission for that ({tool.scope})."}
        if tool.sensitive and not allow_sensitive:
            pid = secrets.token_urlsafe(12)
            self.pending[pid] = {"user_id": p.user_id, "tool": name, "args": args, "expires": time.time() + PENDING_TTL}
            return {"needs_confirmation": True, "pending_id": pid, "summary": tool.summary(args)}
        try:
            return {"result": await tool.handler(self.core, p, args)}
        except (LookupError, ValueError, KeyError, TypeError) as e:
            return {"error": str(e) or type(e).__name__}

    async def handle(self, p: Principal, text: str) -> dict:
        clock24 = self.core.modules["settings"].get("locale.clock_24h")
        hist = self.history.setdefault(p.user_id, [])
        actions: list[dict] = []

        parsed = parse_local(text)
        if parsed:
            name, args = parsed
            out = await self.run_tool(p, name, args)
            actions.append({"tool": name, "args": args, **out})
            if out.get("needs_confirmation"):
                return {"reply": "Please confirm on screen.", "source": "local", "actions": actions,
                        "confirm": {"pending_id": out["pending_id"], "summary": out["summary"]}}
            reply = out["error"] if "error" in out else local_reply(name, args, out["result"], clock24)
            self._remember(hist, text, reply)
            return {"reply": reply, "source": "local", "actions": actions, "confirm": None}

        chain = self.chain(text)
        if not chain:
            reply = ("I can handle tasks, notes, timers, alarms, your calendar, the weather and your smart-home devices on my own. "
                     "For other questions, the household owner can turn on on-device AI or connect Claude in Settings › Assistant.")
            return {"reply": reply, "source": "none", "actions": [], "confirm": None}

        for i, provider in enumerate(chain):
            reply, confirm, done = await self._converse(p, provider, text, hist, actions, can_hand_over=i + 1 < len(chain))
            if done:
                break
        self._remember(hist, text, reply)
        return {"reply": reply, "source": provider.kind, "answered_by": provider.label, "handed_over": i > 0,
                "actions": actions, "confirm": confirm}

    async def _converse(self, p: Principal, provider, text: str, hist: list[dict], actions: list[dict],
                        can_hand_over: bool) -> tuple[str, dict | None, bool]:
        """One provider's attempt: (reply, confirmation, finished). Not finished means the next,
        more capable one should take over; it is told what was already done, so nothing happens twice."""
        system = SYSTEM_PROMPT.format(name=p.name, now=datetime.now().strftime("%A %d %B %Y, %H:%M"))
        before = [a for a in actions if "error" not in a]
        if before:
            system += ("\nAnother assistant already started on this request and did the following. Do not do these again: "
                       + "; ".join(f"{a['tool']} {_json(a['args'])}" for a in before)[:2000])
        conv = provider.begin(system, hist, text)
        allowed = [t for t in TOOLS if p.can(t.scope)] + ([HAND_OVER] if can_hand_over else [])
        confirm = next(({"pending_id": a["pending_id"], "summary": a["summary"]} for a in reversed(actions)
                        if a.get("needs_confirmation")), None)
        did = 0
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                reply, calls = await provider.complete(conv, allowed)
                if not calls:
                    break
                if can_hand_over and any(c.name == HAND_OVER.name for c in calls):
                    return reply, confirm, False
                results = []
                for c in calls:
                    out = {"error": f"Could not run {c.name}: {c.error}"} if c.error else await self.run_tool(p, c.name, c.args)
                    actions.append({"tool": c.name, "args": c.args, **out})
                    did += "error" not in out
                    if out.get("needs_confirmation"):
                        confirm = {"pending_id": out["pending_id"], "summary": out["summary"]}
                    results.append((c, out))
                provider.add_results(conv, results)
            else:
                return "That took too many steps, so I stopped. Could you ask in a simpler way?", confirm, confirm is not None
        except ProviderError as e:
            # A rejected key or no internet won't get better with a bigger Claude model
            retry = can_hand_over and (provider.kind == "local" or isinstance(e, ModelUnavailable))
            return str(e), confirm, not retry
        if can_hand_over and provider.kind == "local" and not did and (not reply or GAVE_UP_RE.search(reply)):
            return reply, confirm, False
        return reply or "Done.", confirm, True

    async def confirm(self, p: Principal, pending_id: str, approve: bool) -> dict:
        item = self.pending.pop(pending_id, None)
        if not item or item["user_id"] != p.user_id or item["expires"] < time.time():
            raise LookupError("That request has expired. Please ask again.")
        if not approve:
            return {"reply": "OK, I left it alone."}
        out = await self.run_tool(p, item["tool"], item["args"], allow_sensitive=True)
        return {"reply": out.get("error") or "Done.", "result": out}

    @staticmethod
    def _remember(hist: list[dict], user: str, reply: str) -> None:
        hist.extend([{"role": "user", "content": user}, {"role": "assistant", "content": reply}])
        del hist[:-MAX_HISTORY]


def _json(v: Any) -> str:
    return json.dumps(v, default=str)[:8000]


# ---------------------------------------------------------------------------
# HTTP routes
# ---------------------------------------------------------------------------
router = APIRouter(prefix="/assistant", tags=["assistant"])


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class ConfirmIn(BaseModel):
    approve: bool


class KeyIn(BaseModel):
    api_key: str = Field(min_length=10, max_length=600)
    workspace_id: str = Field("", max_length=100)


class PinIn(BaseModel):
    pin: str = Field(max_length=20)


@router.post("/message")
async def message(body: MessageIn, p: Principal = Depends(require("assistant:use")), core: Core = Depends(get_core)):
    return await core.modules["assistant"].handle(p, body.text)


@router.post("/confirm/{pending_id}")
async def confirm(pending_id: str, body: ConfirmIn, p: Principal = Depends(require("assistant:use")),
                  core: Core = Depends(get_core)):
    try:
        return await core.modules["assistant"].confirm(p, pending_id, body.approve)
    except LookupError as e:
        raise HTTPException(410, str(e)) from e


@router.delete("/history")
def clear_history(p: Principal = Depends(require("assistant:use")), core: Core = Depends(get_core)):
    core.modules["assistant"].history.pop(p.user_id, None)
    return {"ok": True}


@router.get("/config")
def get_config(p: Principal = Depends(require("assistant:use")), core: Core = Depends(get_core)):
    s = core.modules["settings"]
    return {"provider": s.get("assistant.provider"), "model": s.get("assistant.model"),
            "models": [{"id": "auto", "name": "Automatic"}, *({"id": m, "name": n} for m, n in MODELS)],
            "local_url": s.get("assistant.local_url"), "local_model": s.get("assistant.local_model"),
            "has_key": core.vault.has(VAULT_KEY),
            "key_hint": key_hint(core.vault.get(VAULT_KEY)) if p.can("assistant:configure") and core.vault.has(VAULT_KEY) else "",
            "tools": [t.name for t in TOOLS]}


@router.get("/local/status")
async def local_status(_: Principal = Depends(require("assistant:use")), core: Core = Depends(get_core)):
    """Is the on-device model server running, and which model does it serve?"""
    s = core.modules["settings"]
    lp = LocalProvider(core.http, s.get("assistant.local_url"), s.get("assistant.local_model"))
    return {"url": s.get("assistant.local_url"), **(await lp.status())}


@router.put("/key")
async def set_key(body: KeyIn, _: Principal = Depends(require("assistant:configure")), core: Core = Depends(get_core)):
    """Save the key, but only if Anthropic accepts it (or can't be asked right now)."""
    key, workspace = clean_key(body.api_key), clean_key(body.workspace_id)
    if workspace and not re.fullmatch(r"wrkspc_[A-Za-z0-9]{8,64}", workspace):
        raise HTTPException(422, "A workspace ID starts with wrkspc_. Find it at platform.claude.com under Settings › Workspaces.")
    if len(key) < 10:
        raise HTTPException(422, "That's too short to be a key.")
    got = await core.modules["assistant"].try_key(key, workspace)
    if got.ok is False:
        return JSONResponse({"detail": "Not saved. " + got.reason, "needs_workspace": got.needs_workspace}, status_code=422)
    core.vault.put(VAULT_KEY, key)
    core.vault.put(WORKSPACE, workspace) if workspace else core.vault.delete(WORKSPACE)
    return {"has_key": True, "key_hint": key_hint(key), **got.as_dict()}


@router.post("/key/check")
async def recheck_key(_: Principal = Depends(require("assistant:configure")), core: Core = Depends(get_core)):
    key = core.vault.get(VAULT_KEY)
    if not key:
        return {"has_key": False, "verified": None, "reason": "No key is saved."}
    return {"has_key": True, **(await core.modules["assistant"].try_key(key, core.vault.get(WORKSPACE) or "")).as_dict()}


@router.post("/key/show")
def show_key(body: PinIn, p: Principal = Depends(require("assistant:configure")), core: Core = Depends(get_core)):
    """The whole saved key, for the owner at the CLOAK screen who enters their PIN. Phones don't have this route."""
    try:
        core.identity.verify_pin(p.user_id, body.pin)
    except AuthError as e:
        raise HTTPException(403 if e.status == 401 else e.status, "Wrong PIN" if e.status == 401 else str(e)) from e
    key = core.vault.get(VAULT_KEY)
    if not key:
        raise HTTPException(404, "No key is saved.")
    return JSONResponse({"api_key": key, "workspace_id": core.vault.get(WORKSPACE) or ""}, headers={"Cache-Control": "no-store"})


@router.delete("/key")
def delete_key(_: Principal = Depends(require("assistant:configure")), core: Core = Depends(get_core)):
    core.vault.delete(VAULT_KEY)
    core.vault.delete(WORKSPACE)
    return {"has_key": False}
