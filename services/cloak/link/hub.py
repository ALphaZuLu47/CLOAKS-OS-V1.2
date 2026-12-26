"""CLOAK's end of the link to phones: pairing, approval on the screen, sessions, requests.

Pairing   CLOAK shows a one-time code (100 random bits, 10 minutes, one use) as a QR code.
          The code itself never goes to a relay; both sides prove they know it. Then CLOAK
          asks on its own screen whether to let that phone in, and shows a 6-digit number
          that must match the phone's. Nothing is given to the phone before "Allow".
Sessions  Every time the app opens, phone and CLOAK prove who they are with keys that never
          leave them, and agree on new keys for that session only.
Requests  go to the phone API (modules/phones.py) with that phone's own permissions. The rest
          of CLOAK can't be reached from here. Unlocking also needs the person's PIN, and
          must be allowed for that phone on the CLOAK screen.

Frames (inside a relay message)
  01 id[8] step[1] noise-message          handshake
  02 session[8] number[8] ciphertext      everything after; the first 17 bytes are authenticated too
Plaintext
  request-id[8] kind[1] part[2] parts[2] length[2] data, zero-padded so sizes say little
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import struct
import time
from collections import OrderedDict
from typing import Any

from cryptography.hazmat.primitives import serialization as ser

from ..common.auth import AuthError, Principal
from .noise import P256, Channel, Handshake, NoiseError
from .relays import Relay, Relays

log = logging.getLogger("cloak.link")

PROLOGUE = b"CLOAK link 1"
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"        # no I, L, O or U, so it can be typed
CODE_CHARS = 20
CODE_TTL = 600
IDLE = 15 * 60
MAX_AGE = 12 * 3600
REMEMBER_REMOVED = 90 * 86400
SESSIONS_PER_PHONE = 4
HANDSHAKES_PER_MINUTE = 20
PART = 20_000                                        # about 27 kB on the wire; relays take at least 64 kB
MAX_PARTS_IN = 16
MAX_REPLY = 1_200_000
PAD = 256
REQ, RES, EVENT = 0, 1, 2
HEAD = struct.Struct(">8sBHHH")
GONE = {"s": 401, "gone": True, "b": {"detail": "This phone was removed from CLOAK"}}
PATH_OK = re.compile(r"/[A-Za-z0-9_\-./:%?=&,+]{0,400}")

MIGRATIONS = [
    """
    CREATE TABLE link_phones (
        phone_id INTEGER PRIMARY KEY REFERENCES phones(id) ON DELETE CASCADE,
        public_key BLOB NOT NULL UNIQUE,
        can_unlock INTEGER NOT NULL DEFAULT 0
    );
    -- Removed phones: kept a while only to tell them to erase themselves
    CREATE TABLE link_removed (
        phone_id INTEGER PRIMARY KEY,
        public_key BLOB NOT NULL,
        removed_at REAL NOT NULL
    )
    """
]


def derive(key: bytes, label: str) -> bytes:
    return hmac.new(key, b"CLOAK link 1 " + label.encode(), hashlib.sha256).digest()


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_CHARS))


def clean_code(code: str) -> bytes:
    c = re.sub(r"[^0-9A-Z]", "", code.upper()).translate(str.maketrans("OIL", "011"))
    return c.encode()


def show_code(code: str) -> str:
    return "-".join(code[i:i + 4] for i in range(0, len(code), 4))


def day(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // 86400)


def box_for(psk: bytes, d: int) -> str:
    """Where CLOAK listens for this phone on day d. Changes daily; only the two of them can work it out."""
    return derive(psk, f"box {d}")[:16].hex()


def reply_box(first_message: bytes) -> str:
    return hashlib.sha256(b"CLOAK link 1 reply" + first_message[:P256.publen]).digest()[:16].hex()


class Session:
    def __init__(self, hs: Handshake, box: str, phone_id: int | None):
        self.sid, self.check = hs.h[:8], int.from_bytes(derive(hs.h, "check")[:4], "big") % 1_000_000
        self.channel, self.box, self.phone_id = Channel(hs.split()), box, phone_id
        self.relays: dict[Relay, float] = {}
        self.began = self.last = time.monotonic()
        self.live = False                            # true once the phone has sent something: only then is it really there
        self.parts: OrderedDict[bytes, dict[int, bytes]] = OrderedDict()
        self.budget, self.budget_at = 60.0, time.monotonic()
        self.ask: dict | None = None

    def spend(self) -> bool:
        now = time.monotonic()
        self.budget = min(60.0, self.budget + (now - self.budget_at) * 15)
        self.budget_at = now
        self.budget -= 1
        return self.budget >= 0

    @property
    def expired(self) -> bool:
        now = time.monotonic()
        return now - self.last > IDLE or now - self.began > MAX_AGE


class Link:
    def __init__(self, core, relays: Relays | None = None):
        self.core = core
        core.storage.migrate("link", MIGRATIONS)
        own = os.environ.get("CLOAK_LINK_RELAYS")    # for development: other relays to use, separated by commas
        self.relays = relays or Relays(self.on_frame, urls=own.split(",") if own else None)
        self.relays.on_frame = self.on_frame
        self._key = None
        self._api = None
        self.codes: dict[str, dict] = {}             # box -> a code on the screen
        self.asks: dict[str, dict] = {}              # phones waiting for "Allow"
        self.half: OrderedDict[bytes, dict] = OrderedDict()   # handshakes: id -> what we answered / are waiting for
        self.sessions: dict[bytes, Session] = {}
        self.boxes: dict[str, tuple[int, bytes]] = {}         # box -> (phone id, psk)
        self._done: OrderedDict[tuple, bytes | None] = OrderedDict()   # replies, so a repeated request isn't done twice
        self._tokens: dict[int, str] = {}
        self._rate: dict[Any, list[float]] = {}
        self._jobs: set[asyncio.Task] = set()

    # ---- keys --------------------------------------------------------------
    def key(self):
        if self._key is None:
            pem = self.core.vault.get("link.key")
            if pem:
                self._key = ser.load_pem_private_key(pem.encode(), None)
            else:
                self._key = P256.generate()
                self.core.vault.put("link.key", self._key.private_bytes(
                    ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()).decode())
        return self._key

    @property
    def on(self) -> bool:
        return bool(self.core.modules["settings"].get("phones.away")) and not self.core.config.offline

    def status(self) -> dict:
        return {"on": bool(self.core.modules["settings"].get("phones.away")), "relays": len(self.relays.ready()),
                "connected": len({s.phone_id for s in self.sessions.values() if s.phone_id and time.monotonic() - s.last < 90})}

    # ---- on the CLOAK screen -------------------------------------------------
    def start_pairing(self, user_id: int) -> dict:
        self._tidy()
        for b in [b for b, c in self.codes.items() if c["user_id"] == user_id]:
            del self.codes[b]                        # only the newest code works
        code = new_code()
        box = derive(code.encode(), "pair box")[:16].hex()
        self.codes[box] = {"user_id": user_id, "psk": derive(code.encode(), "pair key"), "expires": time.monotonic() + CODE_TTL}
        return {"code": show_code(code), "raw": code, "expires_in": CODE_TTL}

    def asking(self, user_id: int | None = None) -> list[dict]:
        self._tidy()
        return [{k: a[k] for k in ("id", "user_id", "user_name", "name", "platform", "check")}
                for a in self.asks.values() if a["state"] == "waiting" and (user_id is None or a["user_id"] == user_id)]

    def answer(self, ask_id: str, allow: bool, by: Principal) -> dict:
        self._tidy()
        a = self.asks.get(ask_id)
        if not a or a["state"] != "waiting":
            raise LookupError("That phone isn't waiting any more. Show a new code.")
        if a["user_id"] != by.user_id and not by.can("users:admin"):
            raise PermissionError("Only they, or an owner, can allow this phone")
        if not allow:
            a["state"] = "denied"
            return {"ok": True}
        phones = self.core.modules["phones"]
        old = self.core.storage.one("SELECT phone_id FROM link_phones WHERE public_key=?", (a["public_key"],))
        if old:
            phones.remove(old["phone_id"])
        pid = phones.add(a["user_id"], a["name"], a["platform"])
        psk = secrets.token_bytes(32)
        self.core.vault.put(f"link.phone.{pid}", psk.hex())
        self.core.storage.execute("INSERT INTO link_phones (phone_id, public_key) VALUES (?,?)", (pid, a["public_key"]))
        a.update(state="approved", phone_id=pid, psk=psk)
        self.core.modules["notify"].create("phones", f"{a['name']} was connected to CLOAK",
                                           f"It belongs to {a['user_name']}. If this wasn't you, remove it in Settings › Phones.", "high")
        self.core.bus.publish("phones.paired", {"id": pid, "user_id": a["user_id"], "name": a["name"]})
        return {"ok": True, "phone_id": pid}

    def forget(self, phone_id: int) -> None:
        """The phone was removed. From now on the only thing it can hear from CLOAK is "erase yourself"."""
        row = self.core.storage.one("SELECT public_key FROM link_phones WHERE phone_id=?", (phone_id,))
        if row:
            self.core.storage.execute("INSERT OR REPLACE INTO link_removed VALUES (?,?,?)", (phone_id, row["public_key"], time.time()))
            self.core.storage.execute("DELETE FROM link_phones WHERE phone_id=?", (phone_id,))
        self._tokens.pop(phone_id, None)
        for s in [s for s in self.sessions.values() if s.phone_id == phone_id and s.live]:
            try:
                asyncio.get_running_loop()
                self._start(self._send(s, secrets.token_bytes(8), EVENT, b'{"gone":true}'))
            except RuntimeError:                     # not running (tests): it hears when it next asks
                pass

    def _peer(self, phone_id: int) -> tuple[bytes, bool] | None:
        """(the phone's public key, whether it is still welcome)"""
        row = self.core.storage.one("SELECT l.public_key, u.id AS user FROM link_phones l LEFT JOIN phones p ON p.id=l.phone_id "
                                    "LEFT JOIN users u ON u.id=p.user_id WHERE l.phone_id=?", (phone_id,))
        if row:
            return row["public_key"], row["user"] is not None
        row = self.core.storage.one("SELECT public_key FROM link_removed WHERE phone_id=?", (phone_id,))
        return (row["public_key"], False) if row else None

    def set_unlock(self, phone_id: int, allowed: bool) -> None:
        self.core.storage.execute("UPDATE link_phones SET can_unlock=? WHERE phone_id=?", (int(allowed), phone_id))
        self._tokens.pop(phone_id, None)             # new permissions from the next request on

    def info(self) -> dict[int, dict]:
        return {r["phone_id"]: {"away": True, "can_unlock": bool(r["can_unlock"])}
                for r in self.core.storage.query("SELECT * FROM link_phones")}

    # ---- receiving -------------------------------------------------------------
    def _allow(self, who: Any, per_minute: int) -> bool:
        now = time.monotonic()
        t = [x for x in self._rate.get(who, []) if now - x < 60]
        ok = len(t) < per_minute
        if ok:
            t.append(now)
        self._rate[who] = t
        return ok

    async def on_frame(self, box: str, f: bytes, relay: Relay) -> None:
        try:
            if len(f) > 26 and f[0] == 1:
                await self._handshake(box, f[1:9], f[9], f[10:], relay)
            elif len(f) > 33 and f[0] == 2:
                await self._message(f, relay)
        except (NoiseError, ValueError, KeyError, struct.error) as e:
            log.info("link: ignored a message (%s)", e)      # not genuine: say nothing back
        except Exception:  # noqa: BLE001 - one bad message must not stop the link
            log.exception("link")

    async def _handshake(self, box: str, hid: bytes, step: int, msg: bytes, relay: Relay) -> None:
        known = self.half.get(hid)
        if step == 0:
            if known:                                # a repeat, or the same through another relay
                if known["first"] == msg:
                    await relay.send(known["box"], known["reply"])
                return
            if box in self.codes:
                c = self.codes[box]
                if c["expires"] < time.monotonic() or not self._allow("pair", HANDSHAKES_PER_MINUTE):
                    return
                hs = Handshake("XXpsk0", False, c["psk"], self.key(), prologue=PROLOGUE)
                hs.read(msg)
                extra = {"hs": hs, "code": box}
            elif box in self.boxes:
                pid, psk = self.boxes[box]
                if not self._allow(pid, HANDSHAKES_PER_MINUTE):
                    return
                peer = self._peer(pid)
                if not peer:
                    return
                hs = Handshake("KKpsk0", False, psk, self.key(), peer[0], PROLOGUE)
                hs.read(msg)
                extra = {"phone": pid}
            else:
                return
            answer, reply = b"\x01" + hid + b"\x01" + hs.write(), reply_box(msg)
            self.half[hid] = {"first": msg, "reply": answer, "box": reply, "at": time.monotonic(), **extra}
            while len(self.half) > 500:
                self.half.popitem(last=False)
            if "phone" in extra:
                self._add_session(Session(hs, reply, extra["phone"]))
            await relay.send(reply, answer)
        elif step == 2 and known and known.get("hs"):
            c = self.codes.get(known["code"])
            if not c or c["expires"] < time.monotonic():
                return
            hs = copy.copy(known["hs"])              # a forged answer must not spoil the real one
            try:
                who = json.loads(hs.read(msg))
            except (NoiseError, ValueError):
                return
            del known["hs"]
            del self.codes[known["code"]]            # used: nobody else can use this code
            s = Session(hs, known["box"], None)
            user = self.core.storage.one("SELECT name FROM users WHERE id=?", (c["user_id"],))
            if not user:
                return
            name = re.sub(r"[^\w .,'’()-]", "", str(who.get("name", "")))[:40].strip() or "Phone"
            s.ask = {"id": secrets.token_urlsafe(9), "user_id": c["user_id"], "user_name": user["name"], "name": name,
                     "platform": str(who.get("platform", ""))[:20], "check": f"{s.check:06d}", "public_key": hs.rs,
                     "state": "waiting", "expires": time.monotonic() + CODE_TTL, "box": known["code"]}
            self.asks[s.ask["id"]] = s.ask
            self.sessions[s.sid] = s
            self.core.bus.publish("phones.asking", {"id": s.ask["id"], "name": name})

    def _add_session(self, s: Session) -> None:
        mine = sorted((x for x in self.sessions.values() if x.phone_id == s.phone_id), key=lambda x: (x.live, x.last))
        for x in mine[:max(0, len(mine) - SESSIONS_PER_PHONE + 1)]:
            self.sessions.pop(x.sid, None)
        self.sessions[s.sid] = s

    async def _message(self, f: bytes, relay: Relay) -> None:
        s = self.sessions.get(f[1:9])
        if s is None or s.expired:
            return
        plain = s.channel.open(int.from_bytes(f[9:17], "big"), f[17:], f[:17])
        now = time.monotonic()
        s.relays[relay] = now                        # genuine, so answer the same way, even for repeats
        if plain is None:
            return
        s.last, s.live = now, True
        rid, kind, part, parts, length = HEAD.unpack_from(plain)
        data = plain[HEAD.size:HEAD.size + length]
        if kind != REQ or not 0 < parts <= MAX_PARTS_IN or part >= parts or len(data) != length:
            return
        if parts > 1:
            got = s.parts.setdefault(rid, {})
            got[part] = data
            while len(s.parts) > 8:
                s.parts.popitem(last=False)
            if len(got) < parts:
                return
            data = b"".join(got[i] for i in range(parts))
            s.parts.pop(rid, None)
        key = (s.phone_id or s.sid, rid)
        if key in self._done:                        # asked again: repeat the answer, don't do it twice
            if self._done[key] is not None:
                self._start(self._send(s, rid, RES, self._done[key]))
            return
        if not s.spend():
            self._start(self._send(s, rid, RES, b'{"s":429,"b":{"detail":"Too many requests. Wait a moment."}}'))
            return
        self._done[key] = None
        while len(self._done) > 400:
            self._done.popitem(last=False)
        self._start(self._respond(s, key, data))

    def _start(self, coro) -> None:
        t = asyncio.create_task(coro)
        self._jobs.add(t)
        t.add_done_callback(self._jobs.discard)

    # ---- answering ---------------------------------------------------------------
    async def _respond(self, s: Session, key: tuple, data: bytes) -> None:
        try:
            q = json.loads(data)
            if s.phone_id is None:
                out = self._pair_status(s)
            elif not (self._peer(s.phone_id) or (b"", False))[1]:
                out = GONE
            elif q.get("m") == "LINK":
                out = {"s": 200, "b": {"relays": [r.url for r in self.relays.ready()]}}
            elif "batch" in q:
                qs = q["batch"][:12]
                out = {"batch": [await self._call(s, {"m": "GET", "p": x["p"]}) for x in qs]}
            else:
                out = await self._call(s, q)
        except (ValueError, TypeError, KeyError, AttributeError):
            out = {"s": 400, "b": {"detail": "That request made no sense"}}
        except Exception:  # noqa: BLE001
            log.exception("link request")
            out = {"s": 500, "b": {"detail": "Something went wrong on CLOAK"}}
        raw = json.dumps(out, separators=(",", ":")).encode()
        if len(raw) > MAX_REPLY:
            raw = b'{"s":413,"b":{"detail":"That is too big to send to a phone"}}'
        if s.phone_id is None:
            self._done.pop(key, None)                # the answer to "am I in yet?" changes
        else:
            self._done[key] = raw
        await self._send(s, key[1], RES, raw)

    def _pair_status(self, s: Session) -> dict:
        a = s.ask or {}
        if a.get("state") == "approved":
            return {"s": 200, "b": {"state": "approved", "phone_id": a["phone_id"], "key": a["psk"].hex(), "user": a["user_name"],
                                    "relays": [r.url for r in self.relays.ready()]}}
        return {"s": 200, "b": {"state": a.get("state", "denied")}}

    def _token(self, phone_id: int) -> str:
        """This phone's own permissions inside CLOAK. The phone never sees it."""
        if phone_id not in self._tokens:
            from ..modules.phones import PHONE_SCOPES
            row = self.core.storage.one("SELECT p.user_id, l.can_unlock FROM phones p JOIN link_phones l ON l.phone_id=p.id WHERE p.id=?", (phone_id,))
            if not row:
                raise AuthError("This phone was removed")
            self.core.storage.execute("DELETE FROM tokens WHERE label=?", (f"phone:{phone_id}",))
            scopes = PHONE_SCOPES | ({"home:locks"} if row["can_unlock"] else set())
            self._tokens[phone_id] = self.core.identity.issue_token(row["user_id"], f"phone:{phone_id}", scopes)
        return self._tokens[phone_id]

    async def _call(self, s: Session, q: dict) -> dict:
        import httpx
        m, p = str(q["m"]).upper(), str(q["p"])
        if m not in ("GET", "POST", "PUT", "PATCH", "DELETE") or not PATH_OK.fullmatch(p) or ".." in p or "//" in p \
                or p.startswith("/companion/pair"):
            return {"s": 400, "b": {"detail": "Not allowed"}}
        if self._api is None:
            from ..modules.phones import create_companion_app
            self._api = httpx.AsyncClient(transport=httpx.ASGITransport(app=create_companion_app(self.core), client=("phone", 0)),
                                          base_url="http://phone", timeout=60)
        for again in (True, False):
            try:
                tok = self._token(s.phone_id)
            except AuthError:
                return GONE
            r = await self._api.request(m, "/api/v1" + p, json=q["b"] if q.get("b") is not None else None,
                                        headers={"Authorization": "Bearer " + tok})
            if r.headers.get("x-cloak-signed-out") and again:       # the token ran out: make a new one, once
                self._tokens.pop(s.phone_id, None)
                continue
            break
        try:
            return {"s": r.status_code, "b": r.json() if r.content else None}
        except ValueError:
            return {"s": 502, "b": None}

    async def _send(self, s: Session, rid: bytes, kind: int, data: bytes) -> None:
        # The two relays this phone used most recently; whatever is connected if those are gone
        via = [r for r in sorted(s.relays, key=lambda r: -s.relays[r]) if r in self.relays.up.values()][:2] or self.relays.ready()[:3]
        parts = max(1, -(-len(data) // PART))
        for i in range(parts):
            d = data[i * PART:(i + 1) * PART]
            plain = HEAD.pack(rid, kind, i, parts, len(d)) + d
            plain += bytes(-len(plain) % PAD)
            head = b"\x02" + s.sid + s.channel.sent.to_bytes(8, "big")
            frame = head + s.channel.seal(plain, head)[1]
            await asyncio.gather(*(r.send(s.box, frame) for r in via))

    # ---- keeping going --------------------------------------------------------------
    def _tidy(self) -> None:
        now = time.monotonic()
        self.codes = {b: c for b, c in self.codes.items() if c["expires"] > now}
        self.asks = {i: a for i, a in self.asks.items() if a["expires"] > now}
        self.sessions = {i: s for i, s in self.sessions.items() if not s.expired}
        for hid in [h for h, v in self.half.items() if now - v["at"] > 2 * 86400]:
            del self.half[hid]
        for w in [w for w, t in self._rate.items() if not t or now - t[-1] > 60]:
            del self._rate[w]

    async def refresh(self) -> None:
        """Listen for every phone, on yesterday's to tomorrow's address, and for codes on the screen."""
        self._tidy()
        d, boxes = day(), {}
        for r in self.core.storage.query("SELECT phone_id FROM link_removed WHERE removed_at < ?", (time.time() - REMEMBER_REMOVED,)):
            self.core.storage.execute("DELETE FROM link_removed WHERE phone_id=?", (r["phone_id"],))
            self.core.vault.delete(f"link.phone.{r['phone_id']}")
        for r in self.core.storage.query("SELECT phone_id FROM link_phones UNION SELECT phone_id FROM link_removed"):
            psk = self.core.vault.get(f"link.phone.{r['phone_id']}")
            if psk:
                for i in (-1, 0, 1):
                    boxes[box_for(bytes.fromhex(psk), d + i)] = (r["phone_id"], bytes.fromhex(psk))
        self.boxes = boxes
        await self.relays.set_boxes(set(boxes) | set(self.codes) | {a["box"] for a in self.asks.values()})

    AREAS = {"pim": "tasks", "notify": "alerts", "home": "home", "users": "me", "phones": "me"}

    async def _tell(self) -> None:
        """Let open apps know what changed, so they needn't keep asking."""
        q = self.core.bus.subscribe("*")
        try:
            while True:
                ev = await q.get()
                areas = {self.AREAS.get(ev.topic.split(".")[0])}
                await asyncio.sleep(3 if ev.topic == "home.device.state" else 0.5)
                while not q.empty():
                    areas.add(self.AREAS.get(q.get_nowait().topic.split(".")[0]))
                areas.discard(None)
                if not areas:
                    continue
                now = time.monotonic()
                for s in list(self.sessions.values()):
                    if s.phone_id and s.live and now - s.last < 60 and (self._peer(s.phone_id) or (b"", False))[1]:
                        await self._send(s, secrets.token_bytes(8), EVENT, json.dumps({"changed": sorted(areas)}).encode())
        finally:
            self.core.bus.unsubscribe(q)

    async def run(self) -> None:
        jobs: list[asyncio.Task] = []
        try:
            while True:
                try:
                    if self.on and not jobs:
                        jobs = [asyncio.create_task(self.relays.run()), asyncio.create_task(self._tell())]
                    elif not self.on and jobs:
                        for t in jobs:
                            t.cancel()
                        await asyncio.gather(*jobs, return_exceptions=True)
                        jobs = []
                        self.sessions.clear()
                        self.codes.clear()
                        self.asks.clear()
                    for t in [t for t in jobs if t.done()]:
                        log.error("link stopped: %r", None if t.cancelled() else t.exception())
                        for x in jobs:
                            x.cancel()
                        jobs = []
                        break
                    if jobs:
                        await self.refresh()
                except Exception:  # noqa: BLE001 - whatever happens, keep trying
                    log.exception("link")
                await asyncio.sleep(1)
        finally:
            for t in jobs:
                t.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            if self._api is not None:
                await self._api.aclose()
