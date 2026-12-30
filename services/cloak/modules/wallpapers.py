"""/api/v1/system/walls: the wallpaper browser.

* A hand-picked collection (data/wallpapers.json, small previews in data/walls): free photos and
  paintings from Wikimedia Commons, NASA and the Art Institute of Chicago. The full picture is
  fetched from its own library when someone chooses it, and kept on this device from then on.
* Search in the same three libraries. None of them needs an account or a key.
* What has been used lately, who made each picture, and an optional change every hour or day.

Only those libraries' own addresses are ever contacted, only https, and every picture is decoded
and saved again as plain pixels before it reaches the screen (system.store_wallpaper).
"""
from __future__ import annotations

import asyncio
import html
import json
import logging
import random
import re
import time
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from .. import looks
from ..common.auth import AuthError, Principal
from ..core import Core, get_core, require

log = logging.getLogger("cloak.wallpapers")
router = APIRouter(prefix="/system/walls", tags=["wallpapers"])
DATA = Path(__file__).parent.parent / "data"
AGENT = "CLOAK-OS/1.0 (https://github.com/ALphaZuLu47/CLOAKS-OS-V1.2; home hub wallpaper browser)"
HOSTS = {"upload.wikimedia.org", "thumb.wikimedia.org", "images-assets.nasa.gov", "www.artic.edu"}
FULL_MAX = 40 * 1024 * 1024
PREVIEW_MAX = 1024 * 1024
SOURCES = {"photos": "Photos", "space": "Space", "art": "Art"}
# A family screen: these never come back from a search
UNFIT = re.compile(r"\b(nud\w*|naked|erotic\w*|sex\w*|porn\w*|topless|breast\w*|genital\w*|penis|vulva|corpse\w*|execution|autopsy|swastika|nazi\w*|dead bod\w*|bathers?|massacre|crucifixion|beheading)\b", re.I)
UNFIT_ART = re.compile(r"\b(susanna|venus|leda|odalisque|model)\b", re.I)
MIGRATIONS = ["""
    CREATE TABLE wall_info (
        photo TEXT PRIMARY KEY, source TEXT NOT NULL UNIQUE, title TEXT NOT NULL, credit TEXT NOT NULL DEFAULT '',
        licence TEXT NOT NULL DEFAULT '', page TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT '', added TEXT NOT NULL DEFAULT (datetime('now')));
    CREATE TABLE wall_recent (id TEXT PRIMARY KEY, used REAL NOT NULL);
"""]


@lru_cache(maxsize=1)
def catalogue() -> dict:
    return json.loads((DATA / "wallpapers.json").read_text())


@lru_cache(maxsize=1)
def by_id() -> dict[str, dict]:
    return {x["id"]: x for x in catalogue()["items"]}


def allowed(url: str) -> str:
    u = urlparse(url)
    if u.scheme != "https" or u.hostname not in HOSTS or u.port or u.username:
        raise ValueError("That picture isn't from one of CLOAK's libraries")
    return url


def words(s: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s or ""))).strip()


class Walls:
    def __init__(self, core: Core):
        self.core = core
        core.storage.migrate("wallpapers", MIGRATIONS)
        self.db = core.storage
        self.found: dict[str, dict] = {}          # search results that can be fetched: id -> item
        self.job: dict | None = None              # "get them all" in progress
        self.busy = asyncio.Lock()

    # ---- fetching ------------------------------------------------------------
    async def read(self, url: str, most: int) -> bytes:
        if self.core.config.offline:
            raise ConnectionError("Offline mode is on")
        head = {"User-Agent": AGENT, "AIC-User-Agent": AGENT}
        for _ in range(4):
            allowed(url)
            try:
                async with self.core.http.stream("GET", url, headers=head, follow_redirects=False, timeout=60) as r:
                    if r.is_redirect:
                        url = str(r.next_request.url) if r.next_request else ""
                        continue
                    if r.status_code == 429:
                        raise ConnectionError("The picture library is busy. Try again in a minute")
                    if r.status_code != 200:
                        raise ConnectionError(f"The picture library didn't send it ({r.status_code})")
                    out = bytearray()
                    async for part in r.aiter_bytes():
                        out += part
                        if len(out) > most:
                            raise ConnectionError("That picture is too large")
                    return bytes(out)
            except httpx.HTTPError as e:
                raise ConnectionError(f"Can't reach the picture library ({type(e).__name__}). Is CLOAK online?") from e
        raise ConnectionError("The picture library didn't send it")

    def item(self, wid: str) -> dict:
        it = by_id().get(wid) or self.found.get(wid)
        if not it:
            raise KeyError(wid)
        return it

    def have(self, wid: str) -> str | None:
        from .system import wallpaper_dir
        row = self.db.one("SELECT photo FROM wall_info WHERE source=?", (wid,))
        if row and (wallpaper_dir(self.core) / f"{row['photo'][6:]}.jpg").is_file():
            return row["photo"]
        return None

    async def fetch(self, wid: str) -> str:
        """The full picture on this device: "photo:<hash>"."""
        it = self.item(wid)
        if got := self.have(wid):
            return got
        from .system import store_wallpaper
        data = await self.read(it["url"], FULL_MAX)
        photo = await asyncio.to_thread(store_wallpaper, self.core, data, FULL_MAX)
        self.db.execute("INSERT OR REPLACE INTO wall_info (photo, source, title, credit, licence, page, category) VALUES (?,?,?,?,?,?,?)",
                        (photo, wid, it["title"][:200], it.get("by", "")[:200], it.get("lic", ""), it.get("page", ""), it.get("cat", "")))
        self.core.bus.publish("wallpaper.saved", {"id": wid, "photo": photo})
        return photo

    async def fetch_all(self, cat: str) -> None:
        todo = [x["id"] for x in catalogue()["items"] if x["cat"] == cat]
        self.job = {"category": cat, "done": 0, "of": len(todo), "failed": 0, "error": ""}
        try:
            for wid in todo:
                try:
                    if not self.have(wid):
                        await self.fetch(wid)
                        await asyncio.sleep(1)                      # these are free, shared libraries
                    self.job["done"] += 1
                except (ConnectionError, ValueError) as e:
                    self.job["failed"] += 1
                    self.job["error"] = str(e)
                    if self.job["failed"] >= 3:
                        break
                    await asyncio.sleep(10)
                self.core.bus.publish("wallpaper.progress", self.job)
        finally:
            job, self.job = self.job, None
            self.core.bus.publish("wallpaper.progress", {**job, "finished": True})

    # ---- searching -----------------------------------------------------------
    async def ask(self, url: str, **params) -> dict:
        if self.core.config.offline:
            raise ConnectionError("Offline mode is on")
        try:
            r = await self.core.http.get(url, params=params, headers={"User-Agent": AGENT, "AIC-User-Agent": AGENT}, timeout=25)
            if r.status_code == 429:
                raise ConnectionError("The picture library is busy. Try again in a minute")
            r.raise_for_status()
            d = r.json()
            if "error" in d and "query" not in d:                  # Wikimedia says "busy" with a 200
                raise ConnectionError("The picture library is busy. Try again in a minute")
            return d
        except (httpx.HTTPError, ValueError) as e:
            raise ConnectionError("Can't reach the picture library right now") from e

    async def search(self, q: str, source: str) -> list[dict]:
        if UNFIT.search(q):
            return []
        out = await {"photos": self.search_photos, "space": self.search_space, "art": self.search_art}[source](q)
        out = [x for x in out if not UNFIT.search(x["title"])]
        if len(self.found) > 600:
            self.found.clear()
        self.found.update({x["id"]: x for x in out})
        return [public(x) for x in out]

    async def search_photos(self, q: str) -> list[dict]:
        out: dict[str, dict] = {}
        clean = re.sub(r'["\\:|]', " ", q)
        # Prize-winning pictures first, then the ones Wikimedia's reviewers call "quality images"
        for shelf in ("Q63348049", "Q63348069"):
            d = await self.ask("https://commons.wikimedia.org/w/api.php", action="query", format="json", formatversion=2, generator="search",
                               gsrsearch=f"{clean} haswbstatement:P6731={shelf} filew:>1900", gsrnamespace=6, gsrlimit=40,
                               prop="imageinfo", iiprop="url|size|mime|extmetadata", iiurlwidth=1920, iiextmetadatafilter="LicenseShortName|Artist")
            for p in sorted(d.get("query", {}).get("pages", []), key=lambda p: p.get("index", 0)):
                i = (p.get("imageinfo") or [{}])[0]
                m = i.get("extmetadata", {})
                lic = m.get("LicenseShortName", {}).get("value", "")
                if not i.get("thumburl") or i.get("mime") != "image/jpeg" or not 1.2 <= i["width"] / max(1, i["height"]) <= 2.8:
                    continue
                if not re.match(r"(CC0|Public domain|CC BY(-SA)? [\d.]+)", lic):
                    continue
                name = p["title"].removeprefix("File:")
                small = i["thumburl"].replace("/1920px-", "/330px-") if "/1920px-" in i["thumburl"] else i["thumburl"]
                out.setdefault(name, {"id": f"w:{p['pageid']}", "title": tidy(name), "by": words(m.get("Artist", {}).get("value"))[:90], "lic": lic,
                                      "page": i["descriptionurl"], "url": i["thumburl"].split("?")[0], "small": small.split("?")[0], "cat": "photos"})
            if len(out) >= 18:
                break
        return list(out.values())[:48]

    async def search_space(self, q: str) -> list[dict]:
        d = await self.ask("https://images-api.nasa.gov/search", q=q, media_type="image", page_size=60)
        out = []
        for it in d.get("collection", {}).get("items", []):
            i, links = (it.get("data") or [{}])[0], [x for x in it.get("links", []) if x.get("href", "").lower().endswith(".jpg")]
            sizes = [x for x in links if x.get("width") and x.get("height")]
            if not i.get("nasa_id") or not links or (sizes and not any(1.2 <= x["width"] / x["height"] <= 2.8 for x in sizes)):
                continue
            pick = {re.sub(r".*~|\.jpg$", "", x["href"].lower()): x["href"].replace("http://", "https://").replace(" ", "%20") for x in links}
            full = pick.get("large") or pick.get("orig") or pick.get("medium")
            if not full:
                continue
            out.append({"id": f"n:{i['nasa_id']}", "title": words(i.get("title"))[:120], "by": words(i.get("photographer") or i.get("secondary_creator") or "NASA"),
                        "lic": "Public domain", "page": "https://images.nasa.gov/details/" + quote(i["nasa_id"]), "url": full,
                        "small": pick.get("small") or pick.get("thumb") or full, "cat": "space"})
        return out[:48]

    async def search_art(self, q: str) -> list[dict]:
        d = await self.ask("https://api.artic.edu/api/v1/artworks/search", **{"q": q, "query[term][is_public_domain]": "true", "limit": 60,
                           "fields": "id,title,artist_title,image_id,is_public_domain,thumbnail,colorfulness"})
        out = []
        for a in d.get("data", []):
            t = a.get("thumbnail") or {}
            if not a.get("is_public_domain") or not re.fullmatch(r"[0-9a-f-]{36}", a.get("image_id") or "") or not t.get("height") or not 1.15 <= t["width"] / t["height"] <= 2.8:
                continue
            if UNFIT.search(t.get("alt_text") or "") or UNFIT_ART.search(a["title"]):
                continue
            base = f"https://www.artic.edu/iiif/2/{a['image_id']}/full/"
            out.append({"id": f"a:{a['id']}", "title": words(a["title"])[:120], "by": a.get("artist_title") or "Unknown artist", "lic": "CC0",
                        "page": f"https://www.artic.edu/artworks/{a['id']}", "url": base + "1686,/0/default.jpg", "small": base + "400,/0/default.jpg", "cat": "art"})
        return out[:48]

    # ---- recently used, credits, changing by itself ----------------------------
    def used(self, wid: str) -> None:
        if wid == "none":
            return
        self.db.execute("INSERT INTO wall_recent (id, used) VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET used=excluded.used", (wid, time.time()))
        self.db.execute("DELETE FROM wall_recent WHERE id NOT IN (SELECT id FROM wall_recent ORDER BY used DESC LIMIT 24)")

    def gone(self, photo: str) -> None:
        self.db.execute("DELETE FROM wall_recent WHERE id=?", (photo,))
        self.db.execute("DELETE FROM wall_info WHERE photo=?", (photo,))

    def exists(self, wid: str) -> bool:
        from .system import wallpaper_dir
        return wid in looks.ids("wallpapers") if not wid.startswith("photo:") else (wallpaper_dir(self.core) / f"{wid[6:]}.jpg").is_file()

    def overview(self) -> dict:
        from .system import wallpaper_dir
        files = sorted(wallpaper_dir(self.core).glob("*.jpg"), key=lambda f: f.stat().st_mtime, reverse=True)
        info = {r["photo"]: dict(r) for r in self.db.query("SELECT photo, source, title, credit, licence, page, category FROM wall_info")}
        mine = [{"id": f"photo:{f.stem}", **{k: info.get(f"photo:{f.stem}", {}).get(k, "") for k in ("source", "title", "credit", "licence", "category")}} for f in files]
        here = {m["source"]: m["id"] for m in mine if m["source"]}
        return {"categories": catalogue()["categories"], "items": [{**public(x), "photo": here.get(x["id"], "")} for x in catalogue()["items"]],
                "mine": mine, "sources": SOURCES, "job": self.job, "megabytes": round(sum(f.stat().st_size for f in files) / 1e6),
                "recent": [r["id"] for r in self.db.query("SELECT id FROM wall_recent ORDER BY used DESC") if self.exists(r["id"])][:12]}

    def shuffle(self) -> None:
        """Another of the pictures on this device, when it's time."""
        s = self.core.modules["settings"]
        every = {"hour": 3600, "day": 86400}.get(s.get("appearance.wallpaper_shuffle"))
        if not every:
            return
        last = self.db.one("SELECT used FROM wall_recent ORDER BY used DESC LIMIT 1")
        local = time.localtime()
        due = not last or (time.time() - last["used"] >= every - 30 if every == 3600 else time.strftime("%j", time.localtime(last["used"])) != time.strftime("%j", local) and local.tm_hour >= 4)
        if not due:
            return
        from .system import wallpaper_dir
        now = s.get("appearance.wallpaper")
        ids = [f"photo:{f.stem}" for f in wallpaper_dir(self.core).glob("*.jpg") if f"photo:{f.stem}" != now]
        if not ids:
            return
        old = {r["id"]: r["used"] for r in self.db.query("SELECT id, used FROM wall_recent")}
        ids.sort(key=lambda i: old.get(i, 0))                      # the ones not seen for longest
        s.store("appearance.wallpaper", random.choice(ids[: max(1, len(ids) // 2)]))

    async def run(self) -> None:
        while True:
            await asyncio.sleep(60)
            try:
                self.shuffle()
            except Exception:                                      # a wallpaper must never stop CLOAK
                log.exception("changing the wallpaper")


def tidy(name: str) -> str:
    """"2016 Lake_at-dawn 03.jpg" -> "Lake at dawn"."""
    s = re.sub(r"\.(jpe?g|png|tiff?|webp)$", "", name, flags=re.I).replace("_", " ")
    s = re.sub(r"\b(?:DSC|IMG|LC|MK|DD|HDR|FP|QI)[-\d]*\b|\(\d+\)|\b\d{4}[-–. ]\d{2}[-–. ]\d{2}\b", " ", s)
    s = re.sub(r"[\s,–-]*(?:\bby\b.*)?$", "", re.sub(r"\s+", " ", s)).strip(" ,.-–")
    return (s or name)[:90]


def public(x: dict) -> dict:
    return {k: x.get(k, "") for k in ("id", "title", "by", "lic", "page", "cat", "tone")}


def walls(core: Core = Depends(get_core)) -> Walls:
    return core.modules["wallpapers"]


def _seen(request: Request, token: str, core: Core) -> None:
    """The screen's Image element can't send headers, so the token may come in the address."""
    try:
        p = core.identity.resolve(token or request.headers.get("authorization", "").removeprefix("Bearer ").strip())
    except AuthError as e:
        raise HTTPException(401, "Not signed in") from e
    if not p.can("system:read"):
        raise HTTPException(403, "Not allowed")


def _fail(e: Exception) -> HTTPException:
    return HTTPException(404, "That picture isn't in the list any more. Search again") if isinstance(e, KeyError) else HTTPException(503 if isinstance(e, ConnectionError) else 422, str(e))


class Pick(BaseModel):
    id: str = Field(max_length=200)


class Shelf(BaseModel):
    category: str = Field(max_length=40)


@router.get("")
def library(_: Principal = Depends(require("system:read")), w: Walls = Depends(walls)):
    return w.overview()


@router.get("/search")
async def search(q: str, source: str = "photos", _: Principal = Depends(require("system:basic")), w: Walls = Depends(walls)):
    if source not in SOURCES or not 2 <= len(q.strip()) <= 80:
        raise HTTPException(422, "Type at least two letters")
    try:
        return await w.search(q.strip(), source)
    except ConnectionError as e:
        raise _fail(e) from None


@router.get("/preview")
async def preview(id: str, request: Request, token: str = "", w: Walls = Depends(walls), core: Core = Depends(get_core)):
    _seen(request, token, core)
    f = DATA / "walls" / f"{id}.jpg"
    if (id in by_id() or id in looks.ids("wallpapers")) and f.is_file():
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=604800"})
    try:
        data = await w.read(w.item(id)["small"], PREVIEW_MAX)
    except (KeyError, ConnectionError, ValueError) as e:
        raise _fail(e) from None
    if data[:3] != b"\xff\xd8\xff":
        raise HTTPException(404, "No preview")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


@router.post("/get")
async def get_one(body: Pick, _: Principal = Depends(require("system:basic")), w: Walls = Depends(walls)):
    try:
        async with w.busy:
            return {"photo": await w.fetch(body.id)}
    except (KeyError, ConnectionError, ValueError) as e:
        raise _fail(e) from None


@router.post("/get-all", status_code=202)
async def get_all(body: Shelf, _: Principal = Depends(require("system:basic")), w: Walls = Depends(walls)):
    if body.category not in {c["id"] for c in catalogue()["categories"]}:
        raise HTTPException(404, "No such category")
    if w.job:
        raise HTTPException(409, "Still getting the last ones")
    w.job = {"category": body.category, "done": 0, "of": 0, "failed": 0, "error": ""}
    w.task = asyncio.create_task(w.fetch_all(body.category))
    return {"ok": True}
