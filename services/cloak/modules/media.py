"""/api/v1/media: podcasts, playback, Now Playing and the streaming web apps.

* Podcasts are CLOAK's own: shows come from Apple's public podcast directory
  (the iTunes Search API, no key needed) and episodes from each show's RSS feed.
  Audio plays through mpv on the device.
* Spotify, Apple Music and YouTube are their official web players, opened as app
  windows in Google Chrome by the session agent (os/overlay/usr/lib/cloak/
  cloak-session-agent). Spotify and Apple Music need Chrome's Widevine component,
  which Chromium on ARM lacks, so CLOAK says so instead of failing silently.
* Now Playing reads every media player on the device over MPRIS (the standard Linux
  media-control interface, via playerctl): Chrome tabs, mpv, anything. The same
  controls work for all of them. Players live on the message bus of the screen's session,
  not the system's (hal.session_env). Chrome doesn't say which site is playing, so the open
  windows tell (cloak/mediawatch.py).
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx
from defusedxml import ElementTree as SafeET
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel

from ..common.auth import Principal
from ..core import Core, get_core, require
from ..hal import session_env
from ..mediawatch import art_key
from . import store
from .wallpapers import _seen

ITUNES_SEARCH = "https://itunes.apple.com/search"
FEED_MAX_BYTES = 15 * 1024 * 1024
FEED_CACHE_SECONDS = 30 * 60

WEB_APPS = {
    "spotify": {"name": "Spotify", "url": "https://open.spotify.com/", "needs_drm": True, "kind": "music"},
    "apple-music": {"name": "Apple Music", "url": "https://music.apple.com/", "needs_drm": True, "kind": "music"},
    "youtube": {"name": "YouTube", "url": "https://www.youtube.com/", "needs_drm": False, "kind": "video"},
    "chrome": {"name": "Google Chrome", "url": "https://www.google.com/", "needs_drm": False, "kind": "web"},
    # Runs on this device (store.py); any browser can show it
    "home-assistant": {"name": "Home Assistant", "url": "http://127.0.0.1:8123/", "needs_drm": False, "kind": "home"},
}

MIGRATIONS = [
    """
    CREATE TABLE podcasts (
        id INTEGER PRIMARY KEY,
        apple_id INTEGER,
        title TEXT NOT NULL,
        author TEXT NOT NULL DEFAULT '',
        artwork TEXT NOT NULL DEFAULT '',
        feed TEXT NOT NULL UNIQUE,
        added_at TEXT NOT NULL DEFAULT (datetime('now'))
    )
    """
]


class MediaError(Exception):
    pass


# ---------------------------------------------------------------------------
# RSS parsing (defusedxml: feeds come from the internet)
# ---------------------------------------------------------------------------
ITUNES_NS = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"


def _duration(v: str | None) -> int | None:
    if not v:
        return None
    v = v.strip()
    if v.isdigit():
        return int(v)
    parts = v.split(":")
    try:
        nums = [int(float(x)) for x in parts]
    except ValueError:
        return None
    total = 0
    for n in nums:
        total = total * 60 + n
    return total


def parse_feed(xml: bytes, limit: int = 50) -> dict:
    try:
        root = SafeET.fromstring(xml)
    except Exception as e:  # defusedxml raises on entity bombs and external entities too
        raise MediaError("That podcast feed couldn't be read") from e
    channel = root.find("channel")
    if channel is None:
        raise MediaError("That isn't a podcast feed")
    episodes = []
    for item in channel.findall("item")[:limit]:
        enc = item.find("enclosure")
        url = enc.get("url") if enc is not None else None
        if not url or not url.startswith(("https://", "http://")):
            continue
        guid = (item.findtext("guid") or url).strip()
        episodes.append({
            "guid": guid,
            "title": (item.findtext("title") or "Untitled episode").strip(),
            "published": (item.findtext("pubDate") or "").strip(),
            "duration": _duration(item.findtext(f"{ITUNES_NS}duration")),
            "audio_url": url,
            "summary": re.sub(r"<[^>]+>", "", item.findtext("description") or "")[:500].strip(),
        })
    return {"title": (channel.findtext("title") or "").strip(), "episodes": episodes}


# ---------------------------------------------------------------------------
# Players
# ---------------------------------------------------------------------------
class Mpv:
    """CLOAK's own audio player: one mpv process controlled over its JSON IPC socket."""

    def __init__(self, runtime_dir: Path):
        self.sock = runtime_dir / "mpv.sock"
        self.proc: subprocess.Popen | None = None
        self.now: dict | None = None   # what CLOAK asked it to play

    @staticmethod
    def available() -> bool:
        return shutil.which("mpv") is not None

    def _ensure(self) -> None:
        if self.proc and self.proc.poll() is None:
            return
        if not self.available():
            raise MediaError("mpv isn't installed on this system, so CLOAK can't play audio itself")
        self.sock.parent.mkdir(parents=True, exist_ok=True)
        self.sock.unlink(missing_ok=True)
        self.proc = subprocess.Popen(
            ["mpv", "--idle=yes", "--no-video", "--no-terminal", "--audio-display=no",
             f"--input-ipc-server={self.sock}", "--title=CLOAK Podcasts"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
            env=session_env())      # PipeWire, for the sound, is in the session too
        for _ in range(50):
            if self.sock.exists():
                return
            time.sleep(0.05)
        raise MediaError("The audio player didn't start")

    async def command(self, *args) -> object:
        self._ensure()
        reader, writer = await asyncio.open_unix_connection(str(self.sock))
        try:
            writer.write((json.dumps({"command": list(args)}) + "\n").encode())
            await writer.drain()
            while True:
                line = await asyncio.wait_for(reader.readline(), 5)
                if not line:
                    raise MediaError("The audio player stopped responding")
                msg = json.loads(line)
                if "event" in msg:
                    continue
                if msg.get("error") not in (None, "success"):
                    raise MediaError(f"Audio player: {msg['error']}")
                return msg.get("data")
        finally:
            writer.close()

    async def play(self, url: str, meta: dict) -> None:
        await self.command("loadfile", url, "replace")
        await self.command("set_property", "pause", False)
        self.now = meta

    async def status(self) -> dict | None:
        if not self.now or not self.proc or self.proc.poll() is not None:
            return None
        try:
            pos = await self.command("get_property", "time-pos")
            dur = await self.command("get_property", "duration")
            paused = await self.command("get_property", "pause")
        except (MediaError, OSError, asyncio.TimeoutError):
            return None
        return {**self.now, "player": "cloak", "position": pos, "length": dur, "playing": not paused}


def mpris_players() -> list[dict]:
    """Everything playing media on the device, through playerctl (MPRIS)."""
    if not shutil.which("playerctl"):
        return []
    fmt = "{{playerName}}\t{{status}}\t{{artist}}\t{{title}}\t{{album}}\t{{mpris:length}}\t{{position}}\t{{mpris:artUrl}}"
    try:
        r = subprocess.run(["playerctl", "-a", "metadata", "--format", fmt], capture_output=True, text=True, timeout=5, env=session_env())
    except (OSError, subprocess.TimeoutExpired):
        return []
    return parse_playerctl(r.stdout) if r.returncode == 0 else []


def parse_playerctl(out: str) -> list[dict]:
    players = []
    for line in out.splitlines():
        f = (line.split("\t") + [""] * 8)[:8]
        if not f[0]:
            continue
        to_s = lambda us: round(int(us) / 1_000_000, 1) if us.strip().isdigit() else None  # noqa: E731
        players.append({"player": f[0], "playing": f[1] == "Playing", "status": f[1], "artist": f[2],
                        "title": f[3], "album": f[4], "length": to_s(f[5]), "position": to_s(f[6]),
                        "source": source_of(f[0]), "art_url": f[7]})
    return players


SITES = {urlparse(a["url"]).hostname: app_id for app_id, a in WEB_APPS.items() if a["kind"] in ("music", "video")}
TAB = re.compile(r" [-–] (?:Google Chrome|Chromium)$")


def which_app(title: str, windows: list[dict]) -> tuple[str, str]:
    """(app id, name) of the Chrome window playing this. Chrome only says "Chrome"; its windows
    carry the site (chrome-open.spotify.com__-Default) and, nearly always, the title."""
    seen = []
    for w in windows:
        host = m[1] if (m := re.match(r"(?:chrome|chromium)-([\w.-]+?)__", w["app"])) else ""
        if host:
            app = SITES.get(host, "")
            name = WEB_APPS[app]["name"] if app else host.removeprefix("www.")
        elif TAB.search(w["title"]):                      # a tab: "Song - YouTube - Google Chrome"
            site = TAB.sub("", w["title"]).rpartition(" - ")[2]
            app = next((i for i, a in WEB_APPS.items() if a["name"] == site and i in SITES.values()), "")
            name = WEB_APPS[app]["name"] if app else "Chrome"
        else:
            continue
        seen.append((app, name, w["title"]))
    hits = [s for s in seen if title and title.lower() in s[2].lower()]
    if hits:
        return hits[0][:2]
    players = {s[:2] for s in seen if s[0]}                # nothing matches: sure only if one music or video app is open
    return players.pop() if len(players) == 1 else ("", "Chrome")


def source_of(player: str) -> str:
    p = player.lower()
    if p.startswith(("chrome", "chromium")):
        return "browser"
    if p.startswith("mpv"):
        return "cloak"
    return p.split(".")[0]


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------
class Media:
    def __init__(self, core: Core):
        self.core = core
        core.storage.migrate("media", MIGRATIONS)
        runtime = Path(os.environ.get("CLOAK_RUNTIME_DIR") or os.environ.get("XDG_RUNTIME_DIR") or "/run/cloak")
        self.mpv = Mpv(runtime)
        self._feeds: dict[int, tuple[float, dict]] = {}

    async def search(self, term: str) -> list[dict]:
        if self.core.config.offline:
            raise MediaError("Podcast search needs the internet")
        try:
            r = await self.core.http.get(ITUNES_SEARCH, params={"media": "podcast", "term": term, "limit": 20})
            r.raise_for_status()
            results = r.json().get("results", [])
        except (httpx.HTTPError, ValueError) as e:
            raise MediaError(f"The podcast directory couldn't be reached ({type(e).__name__})") from e
        return [{"apple_id": x.get("collectionId"), "title": x.get("collectionName", ""), "author": x.get("artistName", ""),
                 "artwork": x.get("artworkUrl600") or x.get("artworkUrl100") or "", "feed": x.get("feedUrl")}
                for x in results if x.get("feedUrl", "").startswith("https://") or x.get("feedUrl", "").startswith("http://")]

    def subscriptions(self) -> list[dict]:
        return self.core.storage.query("SELECT * FROM podcasts ORDER BY title COLLATE NOCASE")

    def subscribe(self, feed: str, title: str, author: str = "", artwork: str = "", apple_id: int | None = None) -> dict:
        if not feed.startswith(("https://", "http://")):
            raise MediaError("A podcast feed must be a web address")
        existing = self.core.storage.one("SELECT * FROM podcasts WHERE feed=?", (feed,))
        if existing:
            return existing
        pid = self.core.storage.execute(
            "INSERT INTO podcasts (apple_id, title, author, artwork, feed) VALUES (?, ?, ?, ?, ?)",
            (apple_id, title.strip()[:200] or feed, author.strip()[:200], artwork[:500], feed))
        self.core.bus.publish("media.podcast.subscribed", {"id": pid})
        return self.core.storage.one("SELECT * FROM podcasts WHERE id=?", (pid,))

    def unsubscribe(self, pid: int) -> None:
        if not self.core.storage.execute("DELETE FROM podcasts WHERE id=?", (pid,)):
            raise LookupError("Not subscribed to that podcast")
        self._feeds.pop(pid, None)

    async def episodes(self, pid: int) -> dict:
        show = self.core.storage.one("SELECT * FROM podcasts WHERE id=?", (pid,))
        if not show:
            raise LookupError("Not subscribed to that podcast")
        cached = self._feeds.get(pid)
        if cached and time.time() - cached[0] < FEED_CACHE_SECONDS:
            return {**show, **cached[1]}
        if self.core.config.offline:
            if cached:
                return {**show, **cached[1], "stale": True}
            raise MediaError("Episodes need the internet")
        try:
            async with self.core.http.stream("GET", show["feed"], timeout=20, follow_redirects=True) as r:
                r.raise_for_status()
                buf = bytearray()
                async for chunk in r.aiter_bytes():
                    buf += chunk
                    if len(buf) > FEED_MAX_BYTES:
                        raise MediaError("That podcast feed is too large")
        except httpx.HTTPError as e:
            if cached:
                return {**show, **cached[1], "stale": True}
            raise MediaError(f"The podcast feed couldn't be reached ({type(e).__name__})") from e
        parsed = parse_feed(bytes(buf))
        self._feeds[pid] = (time.time(), parsed)
        return {**show, **parsed}

    async def play_episode(self, pid: int, guid: str) -> dict:
        data = await self.episodes(pid)
        ep = next((e for e in data["episodes"] if e["guid"] == guid), None)
        if not ep:
            raise LookupError("That episode isn't in the feed any more")
        meta = {"title": ep["title"], "artist": data["title"], "source": "podcasts", "podcast_id": pid, "guid": guid}
        await self.mpv.play(ep["audio_url"], meta)
        self.core.bus.publish("media.playing", meta)
        return meta

    async def now(self) -> dict:
        own = await self.mpv.status()
        found = await asyncio.to_thread(mpris_players)
        others = [self.describe(p) for p in found if not p["player"].lower().startswith("mpv")]
        players = ([own] if own else []) + others
        current = next((p for p in players if p.get("playing")), players[0] if players else None)
        return {"current": current, "players": players,
                "available": {"cloak_audio": self.mpv.available(), "mpris": shutil.which("playerctl") is not None}}

    @property
    def session(self) -> Path:
        return Path(os.environ.get("CLOAK_SESSION_DIR", "/run/cloak/session"))

    def describe(self, p: dict) -> dict:
        """Which app this is, in its own name, and its cover."""
        app, name = "", p["player"].split(".")[0].capitalize()
        if p["source"] == "browser":
            try:
                windows = json.loads((self.session / "windows.json").read_text())
            except (OSError, ValueError):
                windows = []
            app, name = which_app(p["title"], windows)
        elif p["source"] in WEB_APPS:                     # a player's own program, from Desktop mode
            name = WEB_APPS[p["source"]]["name"]
        url = p.pop("art_url", "")
        key = art_key(url) if url.startswith("file:") else ""
        if key and (self.session / "art" / key).is_file():
            art = f"/media/art/{key}"
        else:
            art = url if url.startswith("https://") else ""
        return {**p, "app": app, "name": name, "art": art}

    def art(self, key: str) -> bytes:
        if not re.fullmatch(r"[0-9a-f]{24}", key):
            raise LookupError("No such cover")
        try:
            return (self.session / "art" / key).read_bytes()
        except OSError as e:
            raise LookupError("No such cover") from e

    async def control(self, action: str, player: str | None) -> None:
        if player in (None, "cloak") and self.mpv.now:
            if action in ("play", "pause", "toggle"):
                val = {"play": False, "pause": True}.get(action)
                if val is None:
                    await self.mpv.command("cycle", "pause")
                else:
                    await self.mpv.command("set_property", "pause", val)
            elif action == "stop":
                await self.mpv.command("stop")
                self.mpv.now = None
            elif action in ("next", "previous"):
                await self.mpv.command("seek", 30 if action == "next" else -15, "relative")
            return
        if not shutil.which("playerctl"):
            raise MediaError("Media controls aren't available on this system (playerctl is missing)")
        cmd = {"play": "play", "pause": "pause", "toggle": "play-pause", "next": "next", "previous": "previous", "stop": "stop"}[action]
        args = ["playerctl"] + (["-p", player] if player else []) + [cmd]
        r = await asyncio.to_thread(subprocess.run, args, capture_output=True, text=True, timeout=5, env=session_env())
        if r.returncode != 0:
            raise MediaError(r.stderr.strip() or "Nothing is playing")

    # ---- web apps -----------------------------------------------------------
    @staticmethod
    def browsers() -> dict:
        return {"chrome": next((b for b in ("google-chrome-stable", "google-chrome") if shutil.which(b)), None),
                "chromium": next((b for b in ("chromium", "chromium-browser") if shutil.which(b)), None)}

    def apps(self) -> list[dict]:
        b = self.browsers()
        out = []
        for app_id, a in WEB_APPS.items():
            ready = bool(b["chrome"]) or (not a["needs_drm"] and bool(b["chromium"]))
            if app_id == "home-assistant" and not store.installed("home-assistant"):
                out.append({"id": app_id, **a, "ready": False, "note": "Add Home Assistant first, in Apps › Get more apps."})
                continue
            note = "" if ready else ("Needs Google Chrome. Add it in Apps › Get more apps." if a["needs_drm"]
                                     else "Needs a web browser")
            out.append({"id": app_id, **a, "ready": ready, "note": note})
        return out

    def open_app(self, app_id: str) -> dict:
        """Ask the session agent to open (or bring forward) a web app window."""
        a = next((x for x in self.apps() if x["id"] == app_id), None)
        if not a:
            raise LookupError("No such app")
        if not a["ready"]:
            raise MediaError(a["note"])
        q = self.session / "launch"
        try:
            q.mkdir(parents=True, exist_ok=True)
            f = q / f"{time.time_ns()}.json"
            f.write_text(json.dumps({"app": app_id, "url": a["url"]}))
        except OSError as e:
            raise MediaError(f"The display session isn't running ({e.strerror})") from e
        self.core.bus.publish("media.app.opened", {"id": app_id})
        return {"id": app_id, "queued": True}


# ---------------------------------------------------------------------------
# HTTP routes
# ---------------------------------------------------------------------------
router = APIRouter(prefix="/media", tags=["media"])


def media(core: Core = Depends(get_core)) -> Media:
    return core.modules["media"]


def _err(e: Exception) -> HTTPException:
    if isinstance(e, LookupError):
        return HTTPException(404, str(e))
    return HTTPException(503 if "reach" in str(e) or "internet" in str(e) else 409, str(e))


class SubscribeIn(BaseModel):
    feed: str
    title: str = ""
    author: str = ""
    artwork: str = ""
    apple_id: int | None = None


class PlayIn(BaseModel):
    podcast_id: int
    guid: str


class ControlIn(BaseModel):
    action: str
    player: str | None = None


@router.get("/podcasts/search")
async def search(q: str = Query(min_length=2, max_length=100), _: Principal = Depends(require("pim:read")), m: Media = Depends(media)):
    try:
        return await m.search(q)
    except MediaError as e:
        raise _err(e) from e


@router.get("/podcasts")
def subscriptions(_: Principal = Depends(require("pim:read")), m: Media = Depends(media)):
    return m.subscriptions()


@router.post("/podcasts", status_code=201)
def subscribe(body: SubscribeIn, _: Principal = Depends(require("pim:write")), m: Media = Depends(media)):
    try:
        return m.subscribe(body.feed, body.title, body.author, body.artwork, body.apple_id)
    except MediaError as e:
        raise HTTPException(422, str(e)) from e


@router.delete("/podcasts/{pid}")
def unsubscribe(pid: int, _: Principal = Depends(require("pim:write")), m: Media = Depends(media)):
    try:
        m.unsubscribe(pid)
    except LookupError as e:
        raise _err(e) from e
    return {"ok": True}


@router.get("/podcasts/{pid}/episodes")
async def episodes(pid: int, _: Principal = Depends(require("pim:read")), m: Media = Depends(media)):
    try:
        return await m.episodes(pid)
    except (MediaError, LookupError) as e:
        raise _err(e) from e


@router.post("/play")
async def play(body: PlayIn, _: Principal = Depends(require("pim:read")), m: Media = Depends(media)):
    try:
        return await m.play_episode(body.podcast_id, body.guid)
    except (MediaError, LookupError) as e:
        raise _err(e) from e


@router.get("/now")
async def now(_: Principal = Depends(require("pim:read")), m: Media = Depends(media)):
    return await m.now()


@router.get("/art/{key}")
def art(key: str, request: Request, token: str = "", m: Media = Depends(media), core: Core = Depends(get_core)):
    _seen(request, token, core)
    try:
        data = m.art(key)
    except LookupError as e:
        raise _err(e) from e
    kind = "image/png" if data.startswith(b"\x89PNG") else "image/gif" if data.startswith(b"GIF8") else "image/webp" if data.startswith(b"RIFF") else "image/jpeg"
    return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


@router.post("/control")
async def control(body: ControlIn, _: Principal = Depends(require("pim:read")), m: Media = Depends(media)):
    if body.action not in ("play", "pause", "toggle", "next", "previous", "stop"):
        raise HTTPException(422, "action must be play, pause, toggle, next, previous or stop")
    try:
        await m.control(body.action, body.player)
    except (MediaError, OSError) as e:
        raise HTTPException(409, str(e)) from e
    return {"ok": True}


@router.get("/apps")
def apps(_: Principal = Depends(require("apps:launch")), m: Media = Depends(media)):
    return {"apps": m.apps(), "browsers": m.browsers()}


@router.post("/apps/{app_id}/open")
def open_app(app_id: str, _: Principal = Depends(require("apps:launch")), m: Media = Depends(media)):
    try:
        return m.open_app(app_id)
    except (MediaError, LookupError) as e:
        raise _err(e) from e
