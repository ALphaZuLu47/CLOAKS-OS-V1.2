"""Phones: the CLOAK phone app, pairing, and push notifications.

How it fits together
* The phone app is a web app (companion/). It is published at APP_URL, a page that holds
  only the app, and reaches this CLOAK from anywhere through the encrypted link in
  link/hub.py. There is nothing to set up: no account, no server, no router changes.
* Phones can only use the phone API below (create_companion_app): tasks, lists,
  notifications, weather, and home controls. Nothing else of CLOAK is reachable.
* A phone joins by scanning a one-time QR code shown on the CLOAK screen (valid 10
  minutes, single use) and being allowed on that screen. It has its own permissions,
  limited to PHONE_SCOPES: it can't change settings, manage people or build features, and
  can only unlock doors if that was allowed for it, with the person's PIN each time.
  Removing the phone in Settings cuts it off at once.
* For people who prefer their own address, a Cloudflare Tunnel or Tailscale
  (os/remote-access) can publish the same app and API from 127.0.0.1:8472 instead.
* Notifications use standard Web Push (RFC 8030/8291/8292): CLOAK encrypts each
  message for the phone and hands it to Apple's or Google's push service, so it
  arrives over cellular too. Only the encrypted payload passes through them.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import time
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..common.auth import AuthError, Principal
from ..core import Core, get_core, principal, require

log = logging.getLogger("cloak.phones")

PHONE_SCOPES = {"pim:read", "pim:write", "notify:read", "notify:write", "home:read", "home:control",
                "weather:read", "system:read"}
PAIR_TTL = 600
# The app's own page (GitHub Pages, .github/workflows/phone-app.yml): the app and nothing else
APP_URL = "https://alphazulu47.github.io/CLOAKS-OS-V1.2/"
# Push messages only ever go to the phone makers' own services
PUSH_HOSTS = ("push.apple.com", "fcm.googleapis.com", "push.services.mozilla.com", "notify.windows.com")
TOKEN_TTL = 10 * 365 * 24 * 3600
VAULT_KEY = "phones.vapid_private_pem"
DEFAULT_PREFS = {"cloak": True, "tasks_done": True, "tasks_assigned": True, "home_alerts": True}

MIGRATIONS = [
    """
    CREATE TABLE phone_pairings (
        secret_hash TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        expires_at REAL NOT NULL
    );
    CREATE TABLE phones (
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        platform TEXT NOT NULL DEFAULT '',
        prefs TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        last_seen TEXT
    );
    CREATE TABLE push_subs (
        id INTEGER PRIMARY KEY,
        phone_id INTEGER NOT NULL REFERENCES phones(id) ON DELETE CASCADE,
        endpoint TEXT NOT NULL UNIQUE,
        p256dh TEXT NOT NULL,
        auth TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    )
    """
]


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _hash(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


class PushError(Exception):
    pass


class Phones:
    def __init__(self, core: Core):
        self.core = core
        core.storage.migrate("phones", MIGRATIONS)
        self._vapid = None
        self._pair_tries: dict[str, list[float]] = {}
        self._task: asyncio.Task | None = None

    # ---- push keys -------------------------------------------------------
    def vapid(self):
        if self._vapid is None:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import ec
            from py_vapid import Vapid02
            pem = self.core.vault.get(VAULT_KEY)
            if not pem:
                key = ec.generate_private_key(ec.SECP256R1())
                pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()).decode()
                self.core.vault.put(VAULT_KEY, pem)
            self._vapid = Vapid02.from_pem(pem.encode())
        return self._vapid

    def public_key(self) -> str:
        from cryptography.hazmat.primitives import serialization
        raw = self.vapid().public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        return b64u(raw)

    # ---- where phones reach CLOAK ----------------------------------------
    def public_url(self) -> dict:
        s = self.core.modules["settings"]
        if s.get("phones.away"):
            return {"url": APP_URL.rstrip("/"), "via": "link", "away": True}
        url = (s.get("phones.public_url") or "").rstrip("/")
        if url:
            return {"url": url, "via": "cloudflare" if "trycloudflare" not in url else "quick-tunnel", "away": True}
        ts = self.tailscale_name()
        if ts:
            return {"url": f"https://{ts}", "via": "tailscale", "away": True}
        return {"url": "", "via": "none", "away": False}

    def tailscale_name(self) -> str:
        if not shutil.which("tailscale"):
            return ""
        try:
            import subprocess
            out = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=3).stdout
            return (json.loads(out).get("Self") or {}).get("DNSName", "").rstrip(".")
        except Exception:  # noqa: BLE001 - tailscale not running
            return ""

    # ---- pairing ---------------------------------------------------------
    def start_pairing(self, user_id: int) -> dict:
        link = self.core.modules["link"]
        if link.on:
            c = link.start_pairing(user_id)
            url = f"{APP_URL}#pair={c['raw']}"
            return {"secret": c["code"], "link": url, "expires_in": c["expires_in"], "access": self.public_url(), "qr_svg": qr_svg(url)}
        secret = secrets.token_urlsafe(24)
        now = time.time()
        self.core.storage.execute("DELETE FROM phone_pairings WHERE expires_at < ?", (now,))
        self.core.storage.execute("INSERT INTO phone_pairings (secret_hash, user_id, expires_at) VALUES (?,?,?)",
                                  (_hash(secret), user_id, now + PAIR_TTL))
        pub = self.public_url()
        link = f"{pub['url']}/app/#pair={secret}" if pub["url"] else ""
        return {"secret": secret, "link": link, "expires_in": PAIR_TTL, "access": pub,
                "qr_svg": qr_svg(link or f"cloak-pair:{secret}")}

    def check_rate(self, ip: str) -> None:
        now = time.time()
        tries = [t for t in self._pair_tries.get(ip, []) if now - t < 600]
        if len(tries) >= 10:
            raise HTTPException(429, "Too many pairing attempts. Wait ten minutes.")
        tries.append(now)
        self._pair_tries[ip] = tries

    def pair(self, secret: str, name: str, platform: str) -> dict:
        row = self.core.storage.one("SELECT * FROM phone_pairings WHERE secret_hash=?", (_hash(secret),))
        if not row or row["expires_at"] < time.time():
            raise HTTPException(401, "That code has expired or was already used. Show a new one on CLOAK.")
        self.core.storage.execute("DELETE FROM phone_pairings WHERE secret_hash=?", (_hash(secret),))
        pid = self.add(row["user_id"], name, platform)
        token = self.core.identity.issue_token(row["user_id"], label=f"phone:{pid}", scopes=PHONE_SCOPES, ttl=TOKEN_TTL)
        user = self.core.storage.one("SELECT id, name, role FROM users WHERE id=?", (row["user_id"],))
        self.core.bus.publish("phones.paired", {"id": pid, "user_id": row["user_id"], "name": name})
        return {"token": token, "phone_id": pid, "user": user}

    def add(self, user_id: int, name: str, platform: str) -> int:
        # Never reuse a removed phone's number: its key is kept a while so it can be told to erase itself
        pid = self.core.storage.one("SELECT max(ifnull((SELECT max(id) FROM phones),0), ifnull((SELECT max(phone_id) FROM link_removed),0))+1 AS n")["n"]
        return self.core.storage.execute("INSERT INTO phones (id, user_id, name, platform, prefs) VALUES (?,?,?,?,?)",
                                         (pid, user_id, name.strip()[:40] or "Phone", platform[:20], json.dumps(DEFAULT_PREFS)))

    def phone_of(self, p: Principal) -> dict:
        m = re.fullmatch(r"phone:(\d+)", p.label or "")
        row = m and self.core.storage.one("SELECT * FROM phones WHERE id=?", (int(m.group(1)),))
        if not row:
            raise HTTPException(403, "This only works from the CLOAK phone app")
        return row

    def touch(self, phone_id: int) -> None:
        self.core.storage.execute("UPDATE phones SET last_seen=datetime('now','localtime') WHERE id=?", (phone_id,))

    def list(self, user_id: int | None = None) -> list[dict]:
        away = self.core.modules["link"].info()
        rows = self.core.storage.query(
            "SELECT p.*, u.name AS user_name, (SELECT COUNT(*) FROM push_subs s WHERE s.phone_id=p.id) AS push "
            "FROM phones p JOIN users u ON u.id=p.user_id" + (" WHERE p.user_id=?" if user_id else "") + " ORDER BY p.id",
            (user_id,) if user_id else ())
        for r in rows:
            r["prefs"] = {**DEFAULT_PREFS, **json.loads(r["prefs"])}
            r["push"] = bool(r["push"])
            r.update({"away": False, "can_unlock": False, **away.get(r["id"], {})})
        return rows

    def remove(self, phone_id: int) -> None:
        self.core.modules["link"].forget(phone_id)
        self.core.storage.execute("DELETE FROM push_subs WHERE phone_id=?", (phone_id,))
        self.core.storage.execute("DELETE FROM tokens WHERE label=?", (f"phone:{phone_id}",))
        self.core.storage.execute("DELETE FROM phones WHERE id=?", (phone_id,))

    def subscribe(self, phone_id: int, endpoint: str, p256dh: str, auth: str) -> None:
        u = urlparse(endpoint)
        if u.scheme != "https" or not u.hostname or not any(u.hostname == h or u.hostname.endswith("." + h) for h in PUSH_HOSTS):
            raise HTTPException(422, "Not a push endpoint")
        if len(unb64u(p256dh)) != 65 or len(unb64u(auth)) != 16:
            raise HTTPException(422, "Bad push keys")
        self.core.storage.execute("DELETE FROM push_subs WHERE endpoint=?", (endpoint,))
        self.core.storage.execute("INSERT INTO push_subs (phone_id, endpoint, p256dh, auth) VALUES (?,?,?,?)",
                                  (phone_id, endpoint, p256dh, auth))

    def set_prefs(self, phone_id: int, prefs: dict) -> dict:
        row = self.core.storage.one("SELECT prefs FROM phones WHERE id=?", (phone_id,))
        cur = {**DEFAULT_PREFS, **json.loads(row["prefs"])}
        cur.update({k: bool(v) for k, v in prefs.items() if k in DEFAULT_PREFS})
        self.core.storage.execute("UPDATE phones SET prefs=? WHERE id=?", (json.dumps(cur), phone_id))
        return cur

    # ---- sending ---------------------------------------------------------
    def encrypt(self, sub: dict, payload: bytes) -> bytes:
        import http_ece
        from cryptography.hazmat.primitives.asymmetric import ec
        return http_ece.encrypt(payload, private_key=ec.generate_private_key(ec.SECP256R1()),
                                dh=unb64u(sub["p256dh"]), auth_secret=unb64u(sub["auth"]), version="aes128gcm")

    async def send_to(self, sub: dict, message: dict, ttl: int = 86400, urgency: str = "normal") -> bool:
        body = self.encrypt(sub, json.dumps(message).encode())
        u = urlparse(sub["endpoint"])
        auth = self.vapid().sign({"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600,
                                  "sub": "https://" + urlparse(APP_URL).netloc})
        headers = {"TTL": str(ttl), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                   "Urgency": urgency, "Authorization": auth["Authorization"]}
        try:
            r = await self.core.http.post(sub["endpoint"], content=body, headers=headers)
        except Exception as e:  # noqa: BLE001 - offline: the phone still sees it next time the app opens
            log.info("push failed: %s", e)
            return False
        if r.status_code in (404, 410):            # the phone unsubscribed or the app was removed
            self.core.storage.execute("DELETE FROM push_subs WHERE endpoint=?", (sub["endpoint"],))
            return False
        return 200 <= r.status_code < 300

    async def notify(self, users: set[int] | None, pref: str, title: str, body: str = "",
                     url: str = "/app/", tag: str = "", urgency: str = "normal") -> int:
        """Push to every phone of these users (None = everyone) that wants this kind of message."""
        sent = 0
        for ph in self.list():
            if users is not None and ph["user_id"] not in users:
                continue
            if not ph["prefs"].get(pref, True):
                continue
            for sub in self.core.storage.query("SELECT * FROM push_subs WHERE phone_id=?", (ph["id"],)):
                if await self.send_to(sub, {"title": title, "body": body, "url": url, "tag": tag}, urgency=urgency):
                    sent += 1
        return sent

    def _name(self, uid: int | None) -> str:
        row = uid and self.core.storage.one("SELECT name FROM users WHERE id=?", (uid,))
        return row["name"] if row else "Someone"

    async def route(self, topic: str, d: dict) -> None:
        """Decide who hears about what."""
        if topic == "pim.task.completed":
            who = {u for u in (d.get("created_by"), d.get("assigned_to")) if u} - {d.get("by")}
            if who:
                await self.notify(who, "tasks_done", f"✓ {self._name(d.get('by'))} finished a task", d["title"],
                                  url="/app/#tasks", tag=f"task-{d['id']}")
        elif topic == "pim.task.assigned" and d.get("assigned_to"):
            await self.notify({d["assigned_to"]}, "tasks_assigned", f"New task from {self._name(d.get('by'))}", d["title"],
                              url="/app/#tasks", tag=f"task-{d['id']}")
        elif topic == "notify.created" and d.get("source") != "tasks":    # tasks: only the person it's for, above
            await self.notify(None, "cloak", d.get("title", "CLOAK"), d.get("body", ""), url="/app/#alerts",
                              urgency="high" if d.get("priority") == "high" else "normal")
        elif topic == "home.device.state":
            ch, st = d.get("changed") or {}, d.get("state") or {}
            dev = self.core.modules.get("home") and self.core.modules["home"].get(d["id"])
            name = dev["name"] if dev else "A sensor"
            if ch.get("leak") is True:
                await self.notify(None, "home_alerts", "💧 Water leak", f"{name} detected water", url="/app/#home", urgency="high")
            elif ch.get("smoke") is True:
                await self.notify(None, "home_alerts", "🔥 Smoke alarm", f"{name} detected smoke", url="/app/#home", urgency="high")
            elif ch.get("lock") == "unlocked" and st.get("lock") == "unlocked":
                await self.notify(None, "home_alerts", "Door unlocked", f"{name} was unlocked", url="/app/#home")

    async def run(self) -> None:
        q = self.core.bus.subscribe("*")
        try:
            while True:
                ev = await q.get()
                if ev.topic in ("pim.task.completed", "pim.task.assigned", "notify.created", "home.device.state"):
                    try:
                        await self.route(ev.topic, ev.data)
                    except Exception:  # noqa: BLE001 - never let one bad message stop notifications
                        log.exception("push routing failed for %s", ev.topic)
        except asyncio.CancelledError:
            self.core.bus.unsubscribe(q)
            raise


def qr_svg(text: str) -> str:
    try:
        import qrcode
        import qrcode.image.svg
        img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
        return img.to_string(encoding="unicode")
    except ImportError:
        return ""


# ---------------------------------------------------------------------------
# On the CLOAK screen (main API)
# ---------------------------------------------------------------------------
router = APIRouter(prefix="/phones", tags=["phones"])


def _phones(core: Core) -> Phones:
    return core.modules["phones"]


@router.post("/pair")
async def start_pairing(p: Principal = Depends(require("pim:read")), core: Core = Depends(get_core)):
    if (p.label or "").startswith("phone:"):
        raise HTTPException(403, "Add phones from the CLOAK screen")
    return _phones(core).start_pairing(p.user_id)


@router.get("/app-link")
def app_link(p: Principal = Depends(require("pim:read")), core: Core = Depends(get_core)):
    """A QR code anyone in the household can scan to open (and install) the phone app."""
    pub = _phones(core).public_url()
    url = APP_URL if pub["via"] == "link" else f"{pub['url']}/app/" if pub["url"] else ""
    return {"url": url, "access": pub, "qr_svg": qr_svg(url) if url else ""}


@router.get("")
async def list_phones(p: Principal = Depends(require("pim:read")), core: Core = Depends(get_core)):
    ph = _phones(core)
    link, who = core.modules["link"], None if p.can("users:admin") else p.user_id
    return {"phones": ph.list(who), "access": ph.public_url(), "link": link.status(), "asking": link.asking(who)}


class AnswerIn(BaseModel):
    allow: bool


def _on_screen(p: Principal) -> None:
    if (p.label or "").startswith("phone:"):
        raise HTTPException(403, "Do this on the CLOAK screen")


@router.post("/asking/{ask_id}")
async def answer_phone(ask_id: str, body: AnswerIn, p: Principal = Depends(require("pim:read")), core: Core = Depends(get_core)):
    """Let a phone that scanned the code in, or turn it away."""
    _on_screen(p)
    try:
        return core.modules["link"].answer(ask_id, body.allow, p)
    except LookupError as e:
        raise HTTPException(404, str(e.args[0])) from None
    except PermissionError as e:
        raise HTTPException(403, str(e)) from None


class UnlockIn(BaseModel):
    can_unlock: bool
    pin: str = Field("", max_length=8)


@router.patch("/{phone_id}")
async def edit_phone(phone_id: int, body: UnlockIn, p: Principal = Depends(require("pim:read")), core: Core = Depends(get_core)):
    """Whether this phone may unlock doors and open garage doors. Allowing it needs an owner's PIN."""
    _on_screen(p)
    if not p.can("users:admin"):
        raise HTTPException(403, "Only an owner can change this")
    if phone_id not in core.modules["link"].info():
        raise HTTPException(404, "No such phone")
    if body.can_unlock:
        try:
            core.identity.verify_pin(p.user_id, body.pin)
        except AuthError as e:
            raise HTTPException(e.status, str(e)) from None
    core.modules["link"].set_unlock(phone_id, body.can_unlock)
    return {"ok": True}


@router.delete("/{phone_id}", status_code=204)
async def remove_phone(phone_id: int, p: Principal = Depends(require("pim:read")), core: Core = Depends(get_core)):
    row = core.storage.one("SELECT user_id FROM phones WHERE id=?", (phone_id,))
    if not row:
        raise HTTPException(404, "No such phone")
    if row["user_id"] != p.user_id and not p.can("users:admin"):
        raise HTTPException(403, "You can only remove your own phones")
    _phones(core).remove(phone_id)


class TestIn(BaseModel):
    phone_id: int


@router.post("/test")
async def test_push(body: TestIn, p: Principal = Depends(require("pim:read")), core: Core = Depends(get_core)):
    row = core.storage.one("SELECT user_id FROM phones WHERE id=?", (body.phone_id,))
    if not row or (row["user_id"] != p.user_id and not p.can("users:admin")):
        raise HTTPException(404, "No such phone")
    subs = core.storage.query("SELECT * FROM push_subs WHERE phone_id=?", (body.phone_id,))
    if not subs:
        raise HTTPException(409, "That phone hasn't turned on notifications yet")
    ok = [await _phones(core).send_to(s, {"title": "Hello from CLOAK", "body": "Notifications are working.", "url": "/app/"}) for s in subs]
    return {"sent": sum(ok)}


# ---------------------------------------------------------------------------
# Phone app API (served only on the phone port)
# ---------------------------------------------------------------------------
companion = APIRouter(prefix="/companion", tags=["phone app"])


def phone_principal(request: Request, p: Principal = Depends(principal)) -> Principal:
    ph = request.app.state.core.modules["phones"]
    row = ph.phone_of(p)
    ph.touch(row["id"])
    request.state.phone = row
    return p


class PairIn(BaseModel):
    secret: str = Field(min_length=10, max_length=100)
    name: str = Field("Phone", max_length=40)
    platform: str = Field("", max_length=20)


@companion.post("/pair")
def pair(body: PairIn, request: Request, core: Core = Depends(get_core)):
    ip = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for", "").split(",")[0] \
        or (request.client.host if request.client else "")
    ph = _phones(core)
    ph.check_rate(ip)
    return ph.pair(body.secret, body.name, body.platform)


@companion.get("/me")
def me(request: Request, p: Principal = Depends(phone_principal), core: Core = Depends(get_core)):
    ph = request.state.phone
    users = core.storage.query("SELECT id, name, role FROM users ORDER BY id")
    return {"user": {"id": p.user_id, "name": p.name, "role": p.role}, "phone": {"id": ph["id"], "name": ph["name"]},
            "household": users, "vapid_public_key": _phones(core).public_key(),
            "prefs": {**DEFAULT_PREFS, **json.loads(ph["prefs"])}, "scopes": sorted(p.scopes)}


class SubIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: dict[str, str]


@companion.post("/push")
def subscribe(body: SubIn, request: Request, p: Principal = Depends(phone_principal), core: Core = Depends(get_core)):
    _phones(core).subscribe(request.state.phone["id"], body.endpoint, body.keys.get("p256dh", ""), body.keys.get("auth", ""))
    return {"ok": True}


@companion.patch("/prefs")
def prefs(body: dict, request: Request, p: Principal = Depends(phone_principal), core: Core = Depends(get_core)):
    return _phones(core).set_prefs(request.state.phone["id"], body)


@companion.post("/test-push")
async def companion_test(request: Request, p: Principal = Depends(phone_principal), core: Core = Depends(get_core)):
    n = await _phones(core).notify({p.user_id}, "cloak", "Hello from CLOAK", "Notifications are working.")
    return {"sent": n}


@companion.post("/signout")
async def signout(request: Request, p: Principal = Depends(phone_principal), core: Core = Depends(get_core)):
    _phones(core).remove(request.state.phone["id"])
    return {"ok": True}


APP_DIR = Path(__file__).resolve().parents[1] / "companion"


def create_companion_app(core: Core):
    """The small server phones talk to. Only phone-safe routes are mounted here."""
    from fastapi import FastAPI
    from fastapi.responses import FileResponse, RedirectResponse
    from fastapi.staticfiles import StaticFiles

    from . import home as home_mod
    from . import notify, pim, weather

    api = "/api/v1"
    app = FastAPI(title="CLOAK phone API", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core = core
    for r in (companion, pim.router, notify.router, weather.router, home_mod.router):
        app.include_router(r, prefix=api, dependencies=[])

    @app.middleware("http")
    async def phones_only(request: Request, call_next):
        # Every API call here must come from a paired phone (except pairing itself).
        path = request.url.path
        if path.startswith(api) and path not in (f"{api}/companion/pair",):
            tok = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
            try:
                p = core.identity.resolve(tok)
                core.modules["phones"].phone_of(p)
            except (AuthError, HTTPException):
                from fastapi.responses import JSONResponse
                return JSONResponse({"detail": "Pair this phone with CLOAK first"}, status_code=401, headers={"X-Cloak-Signed-Out": "1"})
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        return resp

    @app.get("/")
    def root():
        return RedirectResponse("/app/")

    @app.get("/app/sw.js")
    def sw():   # served with a header that lets it control all of /app/
        return FileResponse(APP_DIR / "sw.js", media_type="text/javascript", headers={"Service-Worker-Allowed": "/app/", "Cache-Control": "no-cache"})

    app.mount("/app", StaticFiles(directory=APP_DIR, html=True), name="app")
    return app
