"""CLOAK Link: phones from anywhere. The real phone code talks to the real hub through relays that misbehave."""
import asyncio
import base64
import json
import os
import random
import re
import shutil
import time
from pathlib import Path

import pytest

from cloak.app import create_app
from cloak.common.config import Config
from cloak.link import hub, noise, relays
from cloak.link.noise import P256, X25519, Channel, Handshake, NoiseError
from relay_server import FakeRelay

ROOT = Path(__file__).resolve().parents[1]
node = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js 22")


# ---------------------------------------------------------------- the building blocks
@pytest.mark.parametrize("pattern", ["XXpsk0", "KKpsk0"])
@pytest.mark.parametrize("we_start", [True, False])
def test_noise_agrees_with_another_implementation(pattern, we_start):
    lib = pytest.importorskip("noise.connection")
    psk, a, b = os.urandom(32), X25519.generate(), X25519.generate()
    raw = lambda k: k.private_bytes_raw()  # noqa: E731
    them = lib.NoiseConnection.from_name(f"Noise_{pattern}_25519_AESGCM_SHA256".encode())
    them.set_as_responder() if we_start else them.set_as_initiator()
    them.set_psks(psk)
    them.set_prologue(b"hello")
    them.set_keypair_from_private_bytes(lib.Keypair.STATIC, raw(b))
    if pattern == "KKpsk0":
        them.set_keypair_from_public_bytes(lib.Keypair.REMOTE_STATIC, X25519.public(a))
    them.start_handshake()
    us = Handshake(pattern, we_start, psk, a, X25519.public(b) if pattern == "KKpsk0" else None, b"hello", X25519)
    turn = we_start
    while not us.done:
        text = os.urandom(random.randrange(40))
        if turn:
            assert them.read_message(us.write(text)) == text
        else:
            assert us.read(bytes(them.write_message(text))) == text
        turn = not turn
    assert them.get_handshake_hash() == us.h
    ch = Channel(us.split())
    for i in range(3):
        assert them.decrypt(ch.seal(b"m%d" % i)[1]) == b"m%d" % i
        assert ch.open(i, bytes(them.encrypt(b"r%d" % i))) == b"r%d" % i


def _pair_of_channels():
    psk, a, b = os.urandom(32), P256.generate(), P256.generate()
    i, r = Handshake("KKpsk0", True, psk, a, P256.public(b)), Handshake("KKpsk0", False, psk, b, P256.public(a))
    r.read(i.write())
    i.read(r.write())
    return Channel(i.split()), Channel(r.split())


def test_channel_takes_any_order_but_nothing_twice_and_nothing_changed():
    a, b = _pair_of_channels()
    msgs = [a.seal(b"%d" % i, b"head") for i in range(3000)]
    order = list(range(500))
    random.shuffle(order)
    for i in order:
        assert b.open(*msgs[i], b"head") == b"%d" % i
        assert b.open(*msgs[i], b"head") is None
    assert b.open(*msgs[2999], b"head") == b"2999"
    assert b.open(*msgs[600], b"head") is None                 # far too old to know: refused
    assert b.open(*msgs[2500], b"head") == b"2500"
    n, c = msgs[2501]
    for bad in ((n, c[:-1] + bytes([c[-1] ^ 1]), b"head"), (n + 1, c, b"head"), (n, c, b"other")):
        with pytest.raises(NoiseError):
            b.open(*bad)
    assert b.open(n, c, b"head") == b"2501"                    # and the fakes didn't use up its number


def test_handshake_needs_the_right_keys():
    psk, a, b, evil = os.urandom(32), P256.generate(), P256.generate(), P256.generate()
    good = lambda: Handshake("KKpsk0", False, psk, b, P256.public(a))  # noqa: E731
    good().read(Handshake("KKpsk0", True, psk, a, P256.public(b)).write())
    for h in (Handshake("KKpsk0", True, os.urandom(32), a, P256.public(b)),     # wrong shared key
              Handshake("KKpsk0", True, psk, evil, P256.public(b)),            # another phone
              Handshake("KKpsk0", True, psk, a, P256.public(evil))):           # meant for another CLOAK
        with pytest.raises(NoiseError):
            good().read(h.write())
    msg = Handshake("KKpsk0", True, psk, a, P256.public(b)).write()
    with pytest.raises(NoiseError):                                             # a point that isn't on the curve
        good().read(b"\x04" + os.urandom(64) + msg[65:])


def test_bip340_signatures():
    # Test vectors 0 to 2 of BIP-340
    for sk, pk, aux, msg, sig in (
        ("0" * 63 + "3", "F9308A019258C31049344F85F89D5229B531C845836F99B08601F113BCE036F9", "0" * 64, "0" * 64,
         "E907831F80848D1069A5371B402410364BDF1C5F8307B0084C55F1CE2DCA821525F66A4A85EA8B71E482A74F382D2CE5EBEEE8FDB2172F477DF4900D310536C0"),
        ("B7E151628AED2A6ABF7158809CF4F3C762E7160F38B4DA56A784D9045190CFEF", "DFF1D77F2A671C5F36183726DB2341BE58FEAE1DA2DECED843240F7B502BA659",
         "0" * 63 + "1", "243F6A8885A308D313198A2E03707344A4093822299F31D0082EFA98EC4E6C89",
         "6896BD60EEAE296DB48A229FF71DFE071BDE413E6D43F917DC8DCF8C78DE33418906D11AC976ABCCB20B091292BFF4EA897EFCB639EA871CFA95F6DE339E4B0A"),
        ("C90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74020BBEA63B14E5C9", "DD308AFEC5777E13121FA72B9CC1B7CC0139715309B086C960E18FD969774EB8",
         "C87AA53824B4D7AE2EB035A2B5BBBCCC080E76CDC6D1692C4B0B62D798E6D906", "7E2D58D8B3BCDF1ABADEC7829054F90DDA9805AAB56C77333024B9D0A508B75C",
         "5831AAEED7B44BB74E5EAB94BA9D4294C49BCF2A60728D8B4C200F50DD313C1BAB745879A5AD954A72C45A91C3A51D3C7ADEA98D82F8481E0E1E03674A6F3FB7")):
        s = relays.Signer(bytes.fromhex(sk))
        assert s.public == bytes.fromhex(pk)
        assert s.sign(bytes.fromhex(msg), bytes.fromhex(aux)) == bytes.fromhex(sig)


def test_phone_and_cloak_know_the_same_relays():
    js = (ROOT / "services/cloak/companion/relays.js").read_text()
    assert re.findall(r"'(wss://[^']+)'", js) == relays.RELAYS and len(set(relays.RELAYS)) == len(relays.RELAYS)


def test_codes():
    c = hub.new_code()
    assert len(c) == 20 and hub.clean_code(hub.show_code(c).lower()) == c.encode()
    assert hub.clean_code("o1Il") == b"0111"


# ---------------------------------------------------------------- the whole thing
class Phone:
    def __init__(self, urls):
        self.urls, self.n, self.waiting, self.notes = urls, 0, {}, asyncio.Queue()

    async def __aenter__(self):
        self.p = await asyncio.create_subprocess_exec("node", str(ROOT / "tests/link_phone.mjs"), json.dumps(self.urls),
                                                      stdin=-1, stdout=-1, limit=2 ** 24)
        self.reader = asyncio.create_task(self._read())
        return self

    async def __aexit__(self, *a):
        self.p.kill()
        await self.p.wait()
        self.reader.cancel()

    async def _read(self):
        while line := await self.p.stdout.readline():
            m = json.loads(line)
            if m.get("id") in self.waiting:
                self.waiting.pop(m["id"]).set_result(m)
            else:
                self.notes.put_nowait(m)

    def start(self, **c):
        self.n += 1
        f = self.waiting[self.n] = asyncio.get_running_loop().create_future()
        self.p.stdin.write((json.dumps({"id": self.n, **c}) + "\n").encode())
        return f

    async def do(self, **c):
        return await asyncio.wait_for(self.start(**c), 60)

    async def ask(self, m, p, b=None, rid=None):
        r = await self.do(do="ask", q={"m": m, "p": p, "b": b}, rid=rid)
        assert "ok" in r, r
        return r["ok"]["s"], r["ok"]["b"]


class House:
    """A CLOAK with the link switched on."""

    def __init__(self, tmp_path, urls, monkeypatch, on=True):
        monkeypatch.setenv("CLOAK_SESSION_DIR", str(tmp_path / "session"))
        monkeypatch.setattr(relays, "WANT", 3)
        self.core = create_app(Config(data_dir=tmp_path / "data"), start_background=False).state.core
        self.link = self.core.modules["link"]
        self.link.relays.urls = urls
        self.uid = self.core.identity.create_user("Alex", "owner", "1234")
        self.kid = self.core.identity.create_user("Sam", "child", "5678")
        self.core.modules["settings"].store("phones.away", on)

    def who(self, uid):
        return self.core.identity.resolve(self.core.identity.issue_token(uid))

    async def __aenter__(self):
        self.task = asyncio.create_task(self.link.run())
        await until(lambda: self.link.relays.ready() or not self.link.on)
        return self

    async def __aexit__(self, *a):
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)
        await self.core.http.aclose()

    async def connect(self, phone, uid=None, **kw):
        code = self.link.start_pairing(uid or self.uid)["code"]
        await asyncio.sleep(1.2)
        f = phone.start(do="pair", code=code, **kw)
        check = (await asyncio.wait_for(phone.notes.get(), 30))["check"]
        await until(lambda: self.link.asking())
        a = self.link.asking()[0]
        assert a["check"] == check
        out = self.link.answer(a["id"], True, self.who(self.uid))
        r = await asyncio.wait_for(f, 40)
        assert r["ok"]["phone_id"] == out["phone_id"] and r["ok"]["extractable"] is False, r
        return out["phone_id"]


async def until(f, seconds=20):
    end = time.monotonic() + seconds
    while not f():
        assert time.monotonic() < end, "took too long"
        await asyncio.sleep(0.05)


@node
def test_phone_from_anywhere(tmp_path, monkeypatch):
    async def go():
        async with FakeRelay(repeat=True) as r1, FakeRelay(tamper=True) as r2, FakeRelay(lose=0.3) as r3:
            urls = [r1.url, r2.url, r3.url]
            async with House(tmp_path, urls, monkeypatch) as h, Phone(urls) as ph:
                pid = await h.connect(ph)
                # it does what the phone app does, as that person
                s, t = await ph.ask("POST", "/tasks", {"title": "Buy milk ✓", "assigned_to": h.kid})
                assert s == 201 and t["title"] == "Buy milk ✓" and t["created_by"] == h.uid
                assert (await ph.ask("GET", "/companion/me"))[1]["phone"]["name"] == "Alex's iPhone"
                r = await ph.do(do="ask", q={"batch": [{"p": "/tasks"}, {"p": "/tasks/lists"}, {"p": "/nothing"}]})
                assert [x["s"] for x in r["ok"]["batch"]] == [200, 200, 404]
                # asking twice with the same id (an answer that got lost) does it once
                rid = os.urandom(8).hex()
                for _ in range(3):
                    assert (await ph.ask("POST", "/tasks", {"title": "Only once"}, rid=rid))[0] == 201
                await ph.do(do="reopen")                                       # also after reconnecting
                assert (await ph.ask("POST", "/tasks", {"title": "Only once"}, rid=rid))[0] == 201
                assert sum(t["title"] == "Only once" for t in (await ph.ask("GET", "/tasks"))[1]) == 1
                # big things both ways
                big = "x" * 45_000
                assert (await ph.ask("POST", "/tasks", {"title": big}))[0] == 422
                for i in range(120):
                    h.core.modules["notify"].create("test", f"Note {i}", "y" * 700)
                assert len((await ph.ask("GET", "/notifications"))[1]) == 100
                # changes show up by themselves
                while not ph.notes.empty():
                    ph.notes.get_nowait()
                h.core.bus.publish("pim.task.created", {"id": 1})
                assert "tasks" in (await asyncio.wait_for(ph.notes.get(), 10))["event"]["changed"]
                # nothing but the phone API can be reached
                for p in ("/system/settings", "/users", "/phones", "/updates", "/assistant/config", "/auth/login"):
                    assert (await ph.ask("GET", p))[0] == 404, p
                for p in ("/../health", "//evil", "/companion/pair", "/tasks/../system/settings", "http://x/"):
                    assert (await ph.ask("GET", p))[0] == 400, p
                # removed on the CLOAK screen: cut off at once, for good
                h.core.modules["phones"].remove(pid)
                for _ in range(2):                                             # and told to erase itself
                    r = (await ph.do(do="ask", q={"m": "GET", "p": "/tasks"}))["ok"]
                    assert r == {"s": 401, "gone": True, "b": {"detail": "This phone was removed from CLOAK"}}
                    await ph.do(do="reopen")
                assert (await ph.do(do="ask", q={"batch": [{"p": "/tasks"}]}))["ok"]["gone"] is True
                # the relays saw nothing readable
                for ev in r1.seen + r2.seen + r3.seen:
                    raw = base64.b64decode(ev["content"])
                    assert not any(w in raw for w in (b"Buy milk", b"Alex's", b"/tasks", b"iPhone", b"batch"))
    asyncio.run(asyncio.wait_for(go(), 150))


@node
def test_attackers_get_nothing(tmp_path, monkeypatch):
    async def go():
        async with FakeRelay() as r1:
            async with House(tmp_path, [r1.url], monkeypatch) as h, Phone([r1.url]) as good, Phone([r1.url]) as bad:
                # a wrong code: silence
                h.link.start_pairing(h.uid)
                r = await bad.do(do="pair", code=hub.new_code())
                assert "No answer" in r["error"] and not h.link.asking()
                # the right code, but nobody taps Allow; then someone taps Don't allow
                code = h.link.start_pairing(h.uid)["code"]
                await asyncio.sleep(1.2)
                f = bad.start(do="pair", code=code)
                await until(lambda: h.link.asking())
                a = h.link.asking()[0]
                assert h.core.storage.query("SELECT * FROM phones") == []
                # the code is used up, so a second phone can't slip in with it
                second = good.start(do="pair", code=code)
                with pytest.raises(PermissionError):                          # a child can't let phones in for others
                    h.link.answer(a["id"], True, h.who(h.kid))
                h.link.answer(a["id"], False, h.who(h.uid))
                assert "said no" in (await asyncio.wait_for(f, 30))["error"]
                assert "No answer" in (await asyncio.wait_for(second, 30))["error"]
                assert h.core.storage.query("SELECT * FROM phones") == []
                # replaying everything a relay ever saw does nothing
                pid = await h.connect(good)
                assert (await good.ask("POST", "/tasks", {"title": "Once"}))[0] == 201
                before = h.core.storage.query("SELECT * FROM tasks") if h.core.storage.one("SELECT name FROM sqlite_master WHERE name='tasks'") else None
                for ev in list(r1.seen):
                    await r1.publish(ev)
                await asyncio.sleep(1)
                if before is not None:
                    assert h.core.storage.query("SELECT * FROM tasks") == before
                assert len((await good.ask("GET", "/tasks"))[1]) == 1
                # noise at the phone's address doesn't hurt either
                for b in list(h.link.boxes):
                    for size in (0, 1, 9, 30, 200, 5000):
                        for kind in (b"\x01", b"\x02", b"\x07"):
                            await h.link.on_frame(b, kind + os.urandom(size), h.link.relays.ready()[0])
                assert (await good.ask("GET", "/tasks"))[0] == 200
                # losing the person's account ends the phone's access
                h.core.identity.create_user("Second", "owner", "4321")
                h.core.identity.delete_user(h.uid)
                assert (await good.do(do="ask", q={"m": "GET", "p": "/tasks"}))["ok"]["gone"] is True, pid
    asyncio.run(asyncio.wait_for(go(), 170))


@node
def test_a_dead_relay_is_replaced_and_the_phone_finds_the_new_one(tmp_path, monkeypatch):
    async def go():
        monkeypatch.setattr(relays, "WANT", 1)
        r1, r2 = FakeRelay(), FakeRelay()
        async with r2:
            await r1.__aenter__()
            async with House(tmp_path, [r1.url, r2.url], monkeypatch) as h, Phone([r1.url, r2.url]) as ph:
                monkeypatch.setattr(relays, "WANT", 1)
                await until(lambda: len(h.link.relays.ready()) >= 1)
                await h.connect(ph)
                await r1.__aexit__()
                await until(lambda: [r.url for r in h.link.relays.ready()] == [r2.url], 40)
                assert (await ph.ask("GET", "/tasks"))[0] == 200
    asyncio.run(asyncio.wait_for(go(), 150))


def test_a_relay_that_does_not_deliver_is_not_used(monkeypatch):
    async def go():
        async with FakeRelay(deliver=False) as dead, FakeRelay() as good:
            monkeypatch.setattr(relays, "WANT", 2)

            async def nothing(*a):
                pass
            pool = relays.Relays(nothing, urls=[dead.url, good.url])
            t = asyncio.create_task(pool.run())
            await until(lambda: pool.ready())
            assert [r.url for r in pool.ready()] == [good.url]
            t.cancel()
            await asyncio.gather(t, return_exceptions=True)
    asyncio.run(go())


def test_off_means_off(tmp_path, monkeypatch):
    async def go():
        async with FakeRelay() as r1:
            async with House(tmp_path, [r1.url], monkeypatch, on=False) as h:
                await asyncio.sleep(2.5)
                assert not r1.subs and not h.link.relays.up                   # not even connected
                h.core.modules["settings"].store("phones.away", True)
                await until(lambda: h.link.relays.ready())
                h.core.modules["settings"].store("phones.away", False)
                await until(lambda: not h.link.relays.up and not r1.subs)
    asyncio.run(go())


def test_doors_need_permission_and_pin(client, owner):
    from test_home import EchoAdapter
    from cloak.home.model import DeviceInfo, cap
    home, link, phones = (client.app.state.core.modules[k] for k in ("home", "link", "phones"))
    echo = EchoAdapter(home)
    home.add_adapter(echo)
    home.upsert(DeviceInfo("test", "front", "Front door", {"lock": cap("lock")}))
    home.upsert(DeviceInfo("test", "garage", "Garage", {"cover": cap("cover"), "position": cap("position")}))
    home.upsert(DeviceInfo("test", "blind", "Kitchen blind", {"cover": cap("cover")}))
    pid = phones.add(1, "iPhone", "ios")
    link.core.storage.execute("INSERT INTO link_phones (phone_id, public_key) VALUES (?,?)", (pid, b"x"))

    def do(device, changes, pin=None):
        s = type("S", (), {"phone_id": pid})
        r = asyncio.run(link._call(s, {"m": "POST", "p": f"/home/devices/test:{device}/set", "b": {"changes": changes, "pin": pin}}))
        link._api = None
        return r["s"]
    ways_in = [("front", {"lock": "unlocked"}), ("garage", {"cover": "open"}), ("garage", {"position": 40})]
    # by default a phone can lock up and close, but never open the house, not even with the right PIN
    assert do("front", {"lock": "locked"}) == do("garage", {"cover": "close"}) == do("blind", {"cover": "open"}) == 200
    n = len(echo.sent)
    assert [do(d, c, "1234") for d, c in ways_in] == [403] * 3
    # allowing it takes the owner's PIN, on the screen
    url = f"/api/v1/phones/{pid}"
    assert client.patch(url, json={"can_unlock": True}).status_code == 401
    assert client.patch(url, json={"can_unlock": True, "pin": "1234"}).status_code == 200
    assert client.get("/api/v1/phones").json()["phones"][0]["can_unlock"] is True
    # then the PIN is needed every time
    assert [do(d, c) for d, c in ways_in] == [428] * 3 and [do(d, c, "0000") for d, c in ways_in] == [403] * 3
    assert len(echo.sent) == n
    assert do("front", {"lock": "unlocked"}, "1234") == 200 and echo.sent[-1] == ("front", {"lock": "unlocked"})
    # guessing locks the PIN
    codes = [do("front", {"lock": "unlocked"}, "9999") for _ in range(6)]
    assert codes[-1] == 429 and do("front", {"lock": "unlocked"}, "1234") == 429


def test_only_the_household_can_answer_and_only_push_services_get_messages(client, owner):
    from fastapi import HTTPException
    core = client.app.state.core
    assert client.post("/api/v1/phones/asking/nope", json={"allow": True}).status_code == 404
    assert client.put("/api/v1/system/settings/phones.away", json={"value": True}).status_code == 200
    d = client.post("/api/v1/phones/pair").json()
    assert d["link"].startswith("https://alphazulu47.github.io/CLOAKS-OS-V1.2/#pair=") and "<svg" in d["qr_svg"]
    pid = core.modules["phones"].add(1, "x", "")
    core.storage.execute("INSERT INTO link_phones (phone_id, public_key) VALUES (?,?)", (pid, b"k"))
    core.modules["phones"].remove(pid)
    pid2 = core.modules["phones"].add(1, "y", "")
    assert pid2 > pid and core.modules["link"]._peer(pid) == (b"k", False) and core.modules["link"]._peer(pid2) is None
    pid = pid2
    for bad in ("https://192.168.1.1/x", "https://evil.example/", "https://push.apple.com.evil.example/", "http://web.push.apple.com/x"):
        with pytest.raises(HTTPException):
            core.modules["phones"].subscribe(pid, bad, "", "")
