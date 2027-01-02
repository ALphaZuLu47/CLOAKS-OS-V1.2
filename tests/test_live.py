"""Live Home: the house file, people from radar readings, the watch, the timeline and cameras. The house here is made up."""
import asyncio
import base64
import gzip
import json
import math
import shutil
import struct
import subprocess
import time
from pathlib import Path

import httpx
import pytest
from conftest import as_user, json_body

from cloak.home import house as H
from cloak.home.model import DeviceInfo, cap
from cloak.home.presence import Presence, to_house

A = "/api/v1/live"


def glb(doc=None):
    j = json.dumps(doc or {"asset": {"version": "2.0"}}).encode()
    j += b" " * (-len(j) % 4)
    return b"glTF" + struct.pack("<II", 2, 20 + len(j)) + struct.pack("<II", len(j), 0x4E4F534A) + j


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def plan(**over):
    """Two rooms side by side downstairs, one upstairs. The way out is at (0, 5)."""
    d = {"format": "cloak-house", "version": 1, "name": "Test house", "turn": 90, "glb": base64.b64encode(glb()).decode(), "floors": [
        {"id": "down", "name": "Downstairs", "height": 0, "outline": box(0, 0, 30, 12), "doors": [[0, 5]],
         "walls": [{"x0": 15, "y0": 0, "x1": 15, "y1": 12, "h": 2.7, "ops": [{"kind": "arch", "from": 5, "to": 8, "sill": 0, "head": 2}]}],
         "rooms": [{"name": "Lounge", "label": [7, 6], "area": 180, "parts": [box(0, 0, 15, 12)]},
                   {"name": "Kitchen", "label": [22, 6], "parts": [box(15, 0, 30, 12)]},
                   {"name": "Cupboard", "label": [29, 1], "small": True, "parts": [box(28, 0, 30, 2)]}]},
        {"id": "up", "name": "Upstairs", "height": 3, "outline": box(0, 0, 30, 12), "walls": [],
         "rooms": [{"name": "Den", "label": [7, 6], "parts": [box(0, 0, 30, 12)]}]}]}
    d.update(over)
    return d


def packed(d):
    return gzip.compress(json.dumps(d).encode())


@pytest.fixture
def lv(client, owner):
    assert client.put(f"{A}/house", content=packed(plan())).status_code == 200
    return client.app.state.core.modules["live"]


def device(client, nid, name, caps, state, room=None, **kw):
    home = client.app.state.core.modules["home"]
    home.upsert(DeviceInfo("demo", nid, name, {c: cap(c) for c in caps}, state=state, **kw))
    if room:
        rid = next(r["id"] for r in home.rooms() if r["name"] == room)
        home.edit(f"demo:{nid}", room_id=rid)
    return f"demo:{nid}"


# ---- the house file ----------------------------------------------------------------------
def test_house_file_is_kept_on_the_device(client, owner, lv, tmp_path):
    r = client.get(f"{A}/house")
    assert r.json()["floors"][0]["rooms"][1]["name"] == "Kitchen" and "private" in r.headers["cache-control"]
    assert client.get(f"{A}/house", headers={"If-None-Match": r.headers["etag"]}).status_code == 304
    f = tmp_path / "data/live/house.cloakhouse"
    assert f.stat().st_mode & 0o077 == 0
    assert client.get(A).json()["rev"] == r.headers["etag"].strip('"')
    assert client.post(f"{A}/rooms").json()["added"] == 2               # "Kitchen" exists from the start, cupboards don't count
    names = {x["name"] for x in client.get("/api/v1/home/rooms").json()}
    assert {"Lounge", "Den", "Kitchen"} <= names and "Cupboard" not in names
    assert client.post(f"{A}/rooms").json()["added"] == 0
    assert client.delete(f"{A}/house").status_code == 204 and client.get(f"{A}/house").status_code == 404 and not f.exists()


@pytest.mark.parametrize("data, says", [
    (b"hello", "isn't a house file"), (json.dumps({"format": "x"}).encode(), "isn't a house file"),
    (packed(plan())[:200], "damaged"), (packed(plan(version=2)), "newer CLOAK"), (packed(plan(floors=[])), "no floors"),
    (packed(plan(glb="AAAA")), "damaged"), (packed(plan(glb="not base64!")), "damaged"),
    (packed(plan(glb=base64.b64encode(glb({"images": [{"uri": "https://example.com/a.png"}]})).decode())), "points outside itself"),
    (packed(plan(floors=[{**plan()["floors"][0], "outline": [[0, 0], [1, 1], ["a", 2]]}])), "no sense"),
    (packed(plan(floors=[{**plan()["floors"][0], "id": "../x"}])), "damaged"),
])
def test_bad_house_files_are_refused(client, owner, data, says):
    r = client.put(f"{A}/house", content=data)
    assert r.status_code == 400 and says in r.json()["detail"]
    assert client.get(A).json()["rev"] == ""


def test_a_huge_unpacked_file_is_refused(monkeypatch):
    monkeypatch.setattr(H, "MAX_OPEN", 10_000)
    with pytest.raises(H.HouseError, match="damaged or cut short"):
        H.read(gzip.compress(b"0" * 5_000_000))


def test_house_file_from_the_usb_stick(client, owner, tmp_path):
    lv = client.app.state.core.modules["live"]
    (tmp_path / "data/house.incoming").write_bytes(packed(plan()))
    lv.take_dropped()
    assert lv.rev and not (tmp_path / "data/house.incoming").exists()
    assert client.get("/api/v1/notifications").json()[0]["title"] == "Your house is in Live Home"
    (tmp_path / "data/house.incoming").write_bytes(b"rubbish")
    lv.take_dropped()
    assert lv.rev and "couldn't be used" in client.get("/api/v1/notifications").json()[0]["title"]


# ---- people ------------------------------------------------------------------------------
def reading(mid, pose, *people, **over):
    """What a module at `pose` reports for people standing at these spots in the house."""
    out = []
    for x, y in people:
        a, dx, dy = math.radians(pose["turn"]), x - pose["x"], y - pose["y"]
        f, r = dx * math.cos(a) + dy * math.sin(a), dx * math.sin(a) - dy * math.cos(a)
        out.append([round((-r if pose.get("flip") else r) * 304.8), round(f * 304.8), 50])
    return {"id": mid, "age": 20, "up": 900, "rssi": -50, "total": 5, "good": 5, "c4": 1, "seen": 40, "checked": True,
            "pose": [round(pose["x"] * 100), round(pose["y"] * 100), round(pose["turn"] * 10), int(bool(pose.get("flip")))],
            "t": [*out, *[[0, 0, 0]] * (3 - len(out))], **over}


LOUNGE, KITCHEN = {"x": 1, "y": 1, "turn": 45}, {"x": 29, "y": 11, "turn": 215}


def test_radar_readings_land_on_the_plan():
    for pose in (LOUNGE, KITCHEN, {"x": 3, "y": 11, "turn": 290, "flip": True}):
        t = reading("0001", pose, (9, 6))["t"][0]
        x, y = to_house(pose, t[0], t[1])
        assert abs(x - 9) < .02 and abs(y - 6) < .02


def test_two_modules_one_person(lv):
    now = 1000.0
    for i in range(12):
        lv.take_readings([reading("0001", LOUNGE, (13 + i * .1, 6)), reading("0002", KITCHEN, (13.5 + i * .1, 6.4))], now + i * .2)
    p = lv.presence.known()
    assert len(p) == 1 and p[0].room == "Lounge" and 13 < p[0].x < 15


def test_people_come_and_go(client, lv):
    now, x = 1000.0, 5.0
    lv.take_readings([reading("0001", LOUNGE, (5, 6))], now)
    lv.take_readings([reading("0001", LOUNGE)], now + 2)
    assert not lv.presence.known() and not lv.presence.people                       # one flicker isn't a person
    for i in range(60):                                                              # a walk from the lounge to the kitchen
        now += .2
        x = 5 + i * .3
        lv.take_readings([reading("0001", LOUNGE, (x, 6)), reading("0002", KITCHEN)], now)
    said = [e["text"] for e in client.get(f"{A}/history").json()["events"] if e["kind"] == "person"]
    assert said == ["Someone is in the Lounge", "Someone went from the Lounge to the Kitchen"]
    for i in range(20):                                                              # sits still: the radar loses them
        lv.take_readings([reading("0001", LOUNGE), reading("0002", KITCHEN)], now + 2 + i)
    p = lv.presence.known()
    assert len(p) == 1 and p[0].quiet and p[0].room == "Kitchen"
    lv.take_readings([reading("0002", KITCHEN, (x + 2, 7))], now + 40)              # gets up again: the same person
    assert [(q.id, q.quiet) for q in lv.presence.known()] == [(p[0].id, False)]
    lv.take_readings([], now + 700)
    lv.take_readings([], now + 700)
    assert not lv.presence.known()                                                  # not claimed to be there for ever
    say = lv.report()["say"]
    assert "moving" not in say or "Nobody" in say


def test_leaving_by_the_door(client, lv):
    now = 1000.0
    for i in range(40):
        now += .2
        lv.take_readings([reading("0001", LOUNGE, (9 - i * .2, 5))], now)
    lv.take_readings([reading("0001", LOUNGE)], now + 2)
    assert not lv.presence.known()
    assert client.get(f"{A}/history").json()["events"][-1]["text"] == "Someone left by the Lounge"


@pytest.mark.parametrize("bad", [{"checked": False}, {"age": 9000}, {"seen": 60000}, {"pose": None}])
def test_modules_that_cannot_be_trusted_draw_nobody(lv, bad):
    for i in range(10):
        lv.take_readings([{**reading("0001", LOUNGE, (6, 6)), **bad}], 1000 + i * .2)
    assert lv.presence.known() == []


def test_spots_behind_the_outside_wall_are_ignored(lv):
    for i in range(10):
        lv.take_readings([reading("0001", LOUNGE, (6, 18))], 1000 + i * .2)
    assert lv.presence.known() == []


def test_odd_answers_from_the_network_are_dropped(lv):
    lv.take_readings([{"id": "<script>"}, {"id": "0001"}, "x", None, reading("0002", KITCHEN, (20, 6))], 1000)
    assert [m["id"] for m in lv.modules] == ["0002"]


def test_a_module_can_be_upstairs(client, lv):
    assert client.put(f"{A}/radar/0001/floor", json={"floor": "up"}).status_code == 200
    assert client.put(f"{A}/radar/0001/floor", json={"floor": "roof"}).status_code == 404
    for i in range(8):
        lv.take_readings([reading("0001", LOUNGE, (6, 6))], 1000 + i * .2)
    assert lv.presence.known()[0].room == "Den"


def test_people_say_where_a_radar_is(client, owner, lv):
    """Its place, turning it, starting over, removing it and adding it back. What people say goes before what the module says."""
    mine = lambda: lv.people_out()["modules"]
    old = reading("0001", LOUNGE, (6, 6))
    lv.take_readings([old], 1000)
    assert mine()[0]["fixed"] is False and mine()[0]["pose"]["x"] == LOUNGE["x"]
    # no module answers on the network here, but a place somebody gave is kept anyway; one worked out by CLOAK needs the module
    assert client.put(f"{A}/radar/0001/pose", json={"x": 3, "y": 2, "turn": 405}).status_code == 503
    spot = {"x": 3, "y": 2, "turn": 405, "flip": True, "floor": "up", "fixed": True, "auto": False}
    assert client.put(f"{A}/radar/0001/pose", json=spot).status_code == 200
    assert client.put(f"{A}/radar/0001/pose", json={**spot, "floor": "roof"}).status_code == 404
    lv.take_readings([old], 1001)
    m = mine()[0]
    assert (m["pose"], m["floor"], m["fixed"], m["auto"], m["checked"]) == ({"x": 3, "y": 2, "turn": 45, "flip": True}, "up", True, False, True)
    assert client.put(f"{A}/radar/0001/auto", json={"auto": True}).status_code == 200 and mine()[0]["auto"] is True
    # start over: no place, and nobody is drawn from it, whatever the module still says
    assert client.post(f"{A}/radar/0001/reset").status_code == 200
    lv.take_readings([old], 1002)
    assert mine()[0]["pose"] is None and lv.presence.spots(mine()) == []
    # removed: gone everywhere, also from the list of things to look at, until it is added back
    assert client.delete(f"{A}/radar/0001").status_code == 200
    lv.take_readings([{**old, "age": 99999}], 1003)
    out = client.get(A).json()
    assert out["modules"] == [] and out["removed"] == ["0001"] and not any("0001" in str(a) for a in out["attention"])
    assert client.post(f"{A}/radar/0001/reset").status_code == 200 and client.get(A).json()["removed"] == []
    kid = as_user(client, "Kid", "child")
    for call in (client.delete(f"{A}/radar/0001", headers=kid), client.post(f"{A}/radar/0001/reset", headers=kid),
                 client.put(f"{A}/radar/0001/pose", json=spot, headers=kid), client.put(f"{A}/spots", json={"show": True}, headers=kid)):
        assert call.status_code == 403
    assert client.delete(f"{A}/radar/../x").status_code in (404, 405)
    assert client.put(f"{A}/spots", json={"show": True}).json() == {"show": True} and client.get(A).json()["spots"] is True


def test_a_placed_radar_stays_listed_without_power(client, owner, lv):
    lv.take_readings([reading("0001", LOUNGE)], 1000)
    client.put(f"{A}/radar/0001/pose", json={"x": 3, "y": 2, "turn": 90, "fixed": True})
    lv.heard, lv.modules = [], []
    lv.shape()                                                        # as after CLOAK restarts
    assert [(m["id"], m["pose"]["x"], m["age"] > 4000) for m in lv.modules] == [("0001", 3, True)]
    lv.take_readings([reading("0002", LOUNGE)], 1001)
    assert sorted(m["id"] for m in lv.modules) == ["0001", "0002"]


def test_starting_over_forgets_what_it_saw_before(client, owner, lv):
    lv.take_readings([reading("0001", LOUNGE, up=900)], time.time())
    steps = lambda *s: b"".join(struct.pack("<Ihh", int(t * 5), 100, 2000) for t in s)
    assert lv.trail_since("0001", steps(100, 899)) == steps(100, 899)
    client.post(f"{A}/radar/0001/reset")
    lv.take_readings([reading("0001", LOUNGE, up=960)], time.time() + 60)
    assert lv.trail_since("0001", steps(100, 899, 930, 955)) == steps(930, 955)
    lv.take_readings([reading("0001", LOUNGE, up=5)], time.time() + 90)      # it was switched off and on: its count starts again
    assert lv.trail_since("0001", steps(1, 4)) == steps(1, 4)


def test_moving_a_radar_takes_its_people_along(client, owner, lv):
    for i in range(8):
        lv.take_readings([reading("0001", LOUNGE, (6 + i * .1, 6))], 1000 + i * .2)
    assert len(lv.presence.known()) == 1
    client.put(f"{A}/radar/0001/pose", json={"x": 3, "y": 2, "turn": 90, "fixed": True})
    assert lv.presence.known() == []                                  # seen from a spot where the radar isn't


def test_radar_answers_come_through_cloak(client, owner, lv, upstream):
    assert client.get(f"{A}/radar/0001/trail").status_code == 503
    upstream.on("192.168.1.60", lambda r: httpx.Response(200, content=b"12345678" if r.url.path == "/trail" else b"ok"))
    lv.radar_ip = "192.168.1.60"
    assert client.get(f"{A}/radar/0001/trail").content == b"12345678"
    assert client.put(f"{A}/radar/0001/pose", json={"x": 8.59, "y": -3.95, "turn": 45.5, "flip": True}).status_code == 200
    r = upstream.calls[-1]
    assert r.url.path == "/pose" and r.headers["x-cloak"] == "1" and r.content == b"0001 859 -395 455 1"
    assert client.get(f"{A}/radar/zz/trail").status_code == 404
    for bad in ("8.8.8.8", "127.0.0.1", "example.com"):
        assert client.put(f"{A}/radar", json={"address": bad}).status_code == 400
    assert client.put(f"{A}/radar", json={"address": "192.168.1.61"}).status_code == 200


# ---- the watch ---------------------------------------------------------------------------
def alerts(client):
    return [n["title"] for n in client.get("/api/v1/notifications").json() if n["source"] == "live"]


def changed(lv, did, **state):
    was = dict(lv.core.modules["home"].state.get(did, {}))
    lv.core.modules["home"].update_state(did, state)
    lv.device_changed({"id": did, "fresh": state, "was": {k: was.get(k) for k in state}})


def test_away_tells_you_night_only_about_doors(client, owner, lv):
    door = device(client, "door", "Back door", ["contact"], {"contact": False})
    pir = device(client, "pir", "Hall sensor", ["motion"], {"motion": False}, "Hallway")
    walk = lambda t: [lv.take_readings([reading("0001", LOUNGE, (6 + i * .1, 6))], t + i * .2) for i in range(8)]
    changed(lv, door, contact=True)
    changed(lv, pir, motion=True)
    walk(1000)
    assert alerts(client) == []                                       # home: nothing to tell
    assert client.post(f"{A}/mode", json={"mode": "night"}).json()["mode"] == "night"
    changed(lv, pir, motion=True)
    changed(lv, door, contact=True)
    changed(lv, door, contact=True)                                   # told once, not every time
    assert alerts(client) == ["Back door just opened"]
    client.post(f"{A}/mode", json={"mode": "away"})
    changed(lv, door, contact=True)
    assert len(alerts(client)) == 1                                   # a minute to get out
    lv.mode_since -= 61
    lv.presence = Presence(lv.house)
    changed(lv, door, contact=True)
    changed(lv, pir, motion=True)
    walk(2000)
    assert set(alerts(client)) == {"Back door just opened", "Movement in the house", "Someone is in the house"}
    assert client.post(f"{A}/mode", json={"mode": "party"}).status_code == 400


def test_timeline_says_who_did_what(client, owner, lv):
    lamp = device(client, "lamp", "Floor lamp", ["power", "brightness"], {"power": False}, "Living room")
    lv.commands[lamp] = ("Alex", time.time())
    changed(lv, lamp, power=True)
    lv.commands.clear()
    changed(lv, lamp, power=False)
    ev = client.get(f"{A}/history").json()["events"]
    assert [e["text"] for e in ev] == ["Floor lamp turned on by Alex", "Floor lamp turned off"]
    assert ev[0]["meta"] == {"id": lamp, "cap": "power", "value": True, "was": False} and ev[0]["room"] == "Living room"


def test_changes_reach_the_timeline_by_themselves(client, owner, lv):
    lamp = device(client, "lamp", "Floor lamp", ["power"], {"power": False})
    home = client.app.state.core.modules["home"]

    async def go():
        t = asyncio.create_task(lv.run_events())
        await asyncio.sleep(.01)
        home.update_state(lamp, {"power": True})
        home.update_state(lamp, {"power": True})                      # a repeat isn't news
        await asyncio.sleep(.05)
        t.cancel()
    asyncio.run(go())
    assert [e["text"] for e in lv.events(0, True)] == ["Floor lamp turned on"]


def test_history_is_small_private_and_can_be_turned_off(client, owner, lv):
    now = time.time() - 300
    for i in range(400):
        lv.take_readings([reading("0001", LOUNGE, (3 + (i % 40) * .2, 6))], now + i * .5)
    lv.flush()
    n = client.app.state.core.storage.one("SELECT count(*) AS n FROM live_tracks")["n"]
    assert 2 <= n <= 5                                                # written about once a minute, to spare a USB stick
    d = client.get(f"{A}/history").json()
    assert len(d["tracks"]) > 60 and d["floors"] == ["down", "up"] and d["tracks"][0][1][0][1] == 0
    child = as_user(client, "Kid", "child")
    k = client.get(f"{A}/history", headers=child).json()
    assert k["tracks"] == [] and not [e for e in k["events"] if e["kind"] == "person"]
    o = client.get(A, headers=child).json()
    assert o["people"] == [] and o["modules"] == [] and "people" not in client.get(f"{A}/report", headers=child).json()["say"]
    assert client.post(f"{A}/mode", json={"mode": "away"}, headers=child).status_code == 403
    assert client.get(f"{A}/cameras", headers=child).status_code == 403
    assert client.put(f"{A}/history", json={"keep": False}, headers=child).status_code == 403
    assert client.put(f"{A}/history", json={"keep": False}).json() == {"history": False}
    assert client.get(f"{A}/history").json()["tracks"] == []
    for i in range(50):
        lv.take_readings([reading("0001", LOUNGE, (3 + i * .1, 6))], time.time() + i)
    lv.flush()
    assert client.get(f"{A}/history").json()["tracks"] == []
    assert client.delete(f"{A}/history").status_code == 204 and client.get(f"{A}/history").json()["events"] == []


def test_old_history_goes_away(client, owner, lv):
    lv.note("light", "Old", ts=time.time() - 8 * 86400)
    lv.note("light", "New")
    client.app.state.core.storage.execute("INSERT INTO live_tracks VALUES (?, x'00')", (int(time.time() - 90000),))
    lv.tidy(time.time())
    assert [e["text"] for e in lv.events(0, True)] == ["New"]
    assert client.app.state.core.storage.query("SELECT * FROM live_tracks") == []


# ---- the report --------------------------------------------------------------------------
def test_home_report(client, owner, lv):
    assert "No devices are connected yet" in lv.report()["say"]
    device(client, "lamp", "Floor lamp", ["power"], {"power": True}, "Living room", kind="light")
    device(client, "front", "Front door", ["lock", "battery"], {"lock": "locked", "battery": 9})
    device(client, "t", "Thermostat", ["temperature", "target_temp"], {"temperature": 21}, "Hallway")
    client.put("/api/v1/system/settings/locale.units", json={"value": "imperial"})
    ask = lambda t: client.post("/api/v1/assistant/message", json={"text": t}).json()["reply"]
    text = ask("give me a home report")
    for bit in ("set to Home", "1 light on: Living room", "The front door is locked", "70°", "Nothing needs your attention"):
        assert bit in text, (bit, text)
    assert "a minute to leave" in ask("put the house to away") and lv.mode == "away"
    assert "web browser" in ask("open live home") or "Opening" in ask("open live home")
    client.post(f"{A}/mode", json={"mode": "home"})
    changed(lv, "demo:front", lock="unlocked")
    r = client.get(f"{A}/report").json()
    assert r["attention"] == 1 and "Front door is unlocked" in r["say"]
    assert {"Front door is unlocked", "Front door needs a new battery soon (9%)"} == {a["text"] for a in lv.attention()}


# ---- where things are ---------------------------------------------------------------------
def test_devices_have_a_place(client, owner, lv):
    lamp = device(client, "lamp", "Floor lamp", ["power"], {"power": True})
    assert client.put(f"{A}/places/{lamp}", json={"floor": "down", "x": 4.5, "y": 3, "h": 1.4}).status_code == 200
    assert client.get(A).json()["places"] == {lamp: {"floor": "down", "x": 4.5, "y": 3, "h": 1.4}}
    assert client.put(f"{A}/places/{lamp}", json={"floor": "attic", "x": 1, "y": 1}).status_code == 404
    assert client.put(f"{A}/places/nope", json={"floor": "down", "x": 1, "y": 1}).status_code == 404
    child = as_user(client, "Kid", "child")
    assert client.put(f"{A}/places/{lamp}", json={"floor": "down", "x": 1, "y": 1}, headers=child).status_code == 403
    client.put(f"{A}/house", content=packed(plan(floors=[plan()["floors"][1]])))      # a new file without that floor
    assert client.get(A).json()["places"] == {}


# ---- cameras -----------------------------------------------------------------------------
JPG = b"\xff\xd8picture\xff\xd9"


def test_cameras_show_a_picture_and_keep_their_address(client, owner, lv, upstream):
    r = client.post(f"{A}/cameras", json={"name": "Entry", "url": "http://me:secret@192.168.1.70/capture",
                                          "place": {"floor": "down", "x": 1, "y": 5, "h": 2.2, "turn": 0, "fov": 75}})
    assert r.status_code == 201 and "secret" not in r.text and "secret" not in client.get(A).text
    cid = r.json()["id"]
    assert client.get(f"{A}/cameras/{cid}/frame").status_code == 502 and client.get(A).json()["cameras"][0]["problem"]
    upstream.on("192.168.1.70", lambda q: httpx.Response(200, content=JPG, headers={"content-type": "image/jpeg"}))
    f = client.get(f"{A}/cameras/{cid}/frame")
    assert f.content == JPG and f.headers["cache-control"] == "no-store" and client.get(A).json()["cameras"][0]["ok"]
    stream = b"--x\r\nContent-Type: image/jpeg\r\n\r\n" + JPG + b"\r\n--x\r\n" + JPG
    upstream.on("192.168.1.70", lambda q: httpx.Response(200, content=stream, headers={"content-type": "multipart/x-mixed-replace; boundary=x"}))
    assert client.get(f"{A}/cameras/{cid}/frame").content == JPG
    upstream.on("192.168.1.70", lambda q: httpx.Response(302, headers={"location": "http://127.0.0.1:8470/api/v1/users"}))
    n = len(upstream.calls)
    assert client.get(f"{A}/cameras/{cid}/frame").status_code == 502 and len(upstream.calls) == n + 1      # not followed
    upstream.on("192.168.1.70", lambda q: httpx.Response(200, content=b"<html>", headers={"content-type": "text/html"}))
    assert "doesn't give a picture" in client.get(f"{A}/cameras/{cid}/frame").json()["detail"]
    assert client.patch(f"{A}/cameras/{cid}", json={"name": "Front hall"}).json()["name"] == "Front hall"
    assert client.delete(f"{A}/cameras/{cid}").status_code == 204
    assert not client.app.state.core.vault.has(f"live.camera.{cid}")


@pytest.mark.parametrize("url", ["http://127.0.0.1:8470/api/v1/users", "http://localhost/x", "https://example.com/a.jpg", "rtsp://192.168.1.5/live",
                                 "file:///etc/passwd", "http://169.254.169.254/latest", "http://[::1]/x", "http://127.0.0.1:5000/api/config"])
def test_cameras_only_from_the_home_network(client, owner, lv, url):
    assert client.post(f"{A}/cameras", json={"name": "X", "url": url}).status_code == 400


def test_frigate_on_this_device_is_fine(client, owner, lv):
    assert client.post(f"{A}/cameras", json={"name": "Yard", "url": "http://127.0.0.1:5000/api/yard/latest.jpg"}).status_code == 201


def seen(kind="new", label="person", sub=None, before=None, camera="entry"):
    return json.dumps({"type": kind, "before": before or {}, "after": {"camera": camera, "label": label, "sub_label": sub}}).encode()


def test_a_recognised_face_names_the_person_there(client, owner, lv):
    client.post(f"{A}/cameras", json={"name": "Entry", "url": "http://192.168.1.70/c.jpg", "detector": "entry",
                                      "place": {"floor": "down", "x": 1, "y": 5, "h": 2.2, "turn": 0, "fov": 75}})
    for i in range(8):
        lv.take_readings([reading("0001", LOUNGE, (6 + i * .1, 6))], 1000 + i * .2)
    lv.detection("frigate/events", seen())
    assert lv.presence.known()[0].name is None
    lv.detection("frigate/events", seen("update", sub=["Sam", .91]))
    lv.detection("frigate/events", seen("update", sub=["Sam", .92], before={"sub_label": ["Sam", .91]}))       # said once
    lv.detection("frigate/events", seen(camera="garden"))
    lv.detection("frigate/events", b"rubbish")
    lv.detection("frigate/events", seen(label="dog"))
    assert lv.presence.known()[0].name == "Sam"
    assert [e["text"] for e in lv.events(0, True) if e["kind"] == "camera"] == ["Someone seen by Entry", "Sam seen by Entry", "A dog seen by Entry"]
    for i in range(8):                                                # two people in the room: it can't tell which one is Sam
        lv.take_readings([reading("0001", LOUNGE, (6.8, 6), (12, 9))], 1002 + i * .2)
    lv.detection("frigate/events", seen(sub=["Robin", .9]))
    assert "Robin" not in [p.name for p in lv.presence.known()]


# ---- the window --------------------------------------------------------------------------
def launched(tmp_path):
    return [json.loads(f.read_text()) for f in sorted((tmp_path / "session/launch").glob("*.json"))]


def test_the_window_signs_in_with_a_one_time_code(client, owner, lv, tmp_path, monkeypatch):
    media = client.app.state.core.modules["media"]
    monkeypatch.setattr(media, "browsers", lambda: {"chrome": None, "chromium": None})
    assert client.post(f"{A}/open").status_code == 503
    monkeypatch.setattr(media, "browsers", lambda: {"chrome": "/usr/bin/google-chrome", "chromium": None})
    assert client.post(f"{A}/open").json() == {"queued": True}
    req = launched(tmp_path)[-1]
    assert req["app"] == "live-home" and req["fresh"] is True
    t = req["url"].split("#t=")[1]
    tok = client.post(f"{A}/session", json={"ticket": t}).json()["token"]
    assert client.post(f"{A}/session", json={"ticket": t}).status_code == 401              # works once
    h = {"Authorization": f"Bearer {tok}"}
    assert client.get(A, headers=h).json()["me"]["name"] == "Alex"
    assert client.get("/api/v1/users", headers=h).status_code == 200 and client.post("/api/v1/users", json={"name": "X", "role": "owner", "pin": "1111"}, headers=h).status_code == 403
    client.post(f"{A}/open")
    assert launched(tmp_path)[-1]["fresh"] is False                                         # the open window comes forward
    kid = as_user(client, "Kid", "child")
    client.post(f"{A}/open", headers=kid)                                                   # someone else: a new window, theirs
    assert launched(tmp_path)[-1]["fresh"] is True and client.get(A, headers=h).status_code == 401
    k = client.post(f"{A}/session", json={"ticket": launched(tmp_path)[-1]["url"].split("#t=")[1]}).json()["token"]
    assert "home:locks" not in client.get(A, headers={"Authorization": f"Bearer {k}"}).json()["me"]["scopes"]
    client.post("/api/v1/auth/logout", headers=kid)
    assert client.get(A, headers={"Authorization": f"Bearer {k}"}).status_code == 401
    client.post(f"{A}/away")
    assert launched(tmp_path)[-1] == {"app": "live-home", "hide": True}


def test_lighting_is_chosen_once_for_every_screen(client, owner, lv):
    assert client.get(A).json()["light"] == "sun"
    tok = client.headers["Authorization"].split()[1]
    with client.websocket_connect(f"{A}/stream?token={tok}") as ws:
        assert client.post(f"{A}/light", json={"light": "lights"}).json() == {"light": "lights"}
        while (seen := ws.receive_json())["topic"] != "live.light":
            pass
        assert (seen["topic"], seen["data"]) == ("live.light", {"light": "lights"})            # the other screens follow at once
    assert client.get(A).json()["light"] == "lights"
    assert client.post(f"{A}/light", json={"light": "disco"}).status_code == 422
    kid = as_user(client, "Kid", "child")                             # the look only, so whoever may switch a lamp may choose it
    assert client.post(f"{A}/light", json={"light": "day"}, headers=kid).status_code == 200 and client.get(A).json()["light"] == "day"


def test_live_connection(client, owner, lv):
    lamp = device(client, "lamp", "Floor lamp", ["power"], {"power": False})
    tok = client.headers["Authorization"].split()[1]
    with client.websocket_connect(f"{A}/stream?token={tok}") as ws:
        lv.core.modules["home"].update_state(lamp, {"power": True})
        assert ws.receive_json()["topic"] == "home.device.state"
        lv.tell("people", lv.people_out())
        assert ws.receive_json()["data"] == {"people": [], "modules": [], "connected": False, "removed": []}
    child = as_user(client, "Kid", "child")["Authorization"].split()[1]
    with client.websocket_connect(f"{A}/stream?token={child}") as ws:
        lv.tell("people", lv.people_out())
        lv.note("person", "Someone is in the Lounge")
        lv.note("light", "Floor lamp turned on")
        assert ws.receive_json()["data"]["text"] == "Floor lamp turned on"                  # nothing about people
    with pytest.raises(Exception):
        with client.websocket_connect(f"{A}/stream?token=nope") as ws:
            ws.receive_json()


def test_the_page_is_served_safely(client):
    r = client.get("/live/")
    assert r.status_code == 200 and "script-src 'self'" in r.headers["content-security-policy"] and "http" not in r.headers["content-security-policy"].replace("ws://", "")
    page = Path(__file__).resolve().parents[1] / "services/cloak/liveview"
    for f in page.rglob("*"):
        assert not f.is_file() or f.suffix in (".html", ".js", ".css", ".txt")              # no house, no pictures, nothing private
    assert "https://" not in "".join(f.read_text() for f in page.glob("*.*") if f.suffix in (".html", ".js", ".css"))


def test_session_agent_opens_live_home(monkeypatch):
    from cloak import session_agent as sa
    has = {"google-chrome-stable": "/usr/bin/google-chrome-stable"}.get
    ok = "http://127.0.0.1:8470/live/#t=" + "a" * 32
    assert sa.build_command("live-home", ok, has) == [sa.RUNNER, f"--app={ok}"]
    for bad in ("http://192.168.1.2:8470/live/", "http://127.0.0.1:8470/api/v1/users", "https://example.com/live/", ok + "&x=1", ok + "\n--no-sandbox"):
        assert sa.build_command("live-home", bad, has) is None
    assert sa.app_id_for(ok) == "chrome-127.0.0.1__live_-Default" and sa.app_id_for("http://127.0.0.1:8123/") == "chrome-127.0.0.1__-Default"
    did = []
    monkeypatch.setattr(sa.shutil, "which", lambda b: f"/usr/bin/{b}")
    monkeypatch.setattr(sa.subprocess, "run", lambda c, **k: did.append(c[2]) or subprocess.CompletedProcess(c, 0))
    monkeypatch.setattr(sa.subprocess, "Popen", lambda c, **k: did.append("open"))
    assert sa.handle({"app": "live-home", "hide": True}) == "hidden"
    assert sa.handle({"app": "live-home", "url": ok, "fresh": False}) == "focused"
    assert sa.handle({"app": "live-home", "url": ok, "fresh": True}) == "launched"
    assert did == ["minimize", "focus", "close", "open"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
@pytest.mark.parametrize("devices,says", [
    ([], "Your house, live"),
    ([("switch", {"power": True})], "All quiet"),                     # no light and no radar: this used to stop the whole page
    ([("thermostat", {"temperature": None})], "All quiet"),
    ([("lock", {"lock": None})], "All quiet"),
    ([("light", {"power": False})], "All lights off"),
    ([("light", {"power": True, "brightness": None}), ("switch", {})], "1 light on"),
])
def test_the_headline_with_any_first_device(devices, says):
    """The real headline code from the page, with a pretend page around it."""
    src = (Path(H.__file__).resolve().parents[1] / "liveview/app.js").read_text()
    line = lambda start: next(x for x in src.splitlines() if x.startswith(start))
    parts = [line("const plural ="), line("const deg ="), line("const known ="), line("const stateOf ="), line("const lit ="),
             src[src.index("function headline()"):src.index("const sameDay")]]
    S = {"devices": [{"id": str(i), "name": "Thing", "kind": k, "state": s, "available": True} for i, (k, s) in enumerate(devices)],
         "cameras": [], "attention": [], "mode": "home", "connected": False, "weather": None, "online": True, "replay": None, "units": "imperial"}
    js = (f"const S={json.dumps(S)},E={{}},$=i=>E[i]??={{textContent:''}},people=()=>[],levelOf=()=>'',isLight=d=>d.kind==='light',join=a=>a.join();\n"
          + "\n".join(parts) + "\nheadline();console.log(E.headline.textContent)")
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    assert r.stdout.strip() == says, r.stderr


PAGE = Path(H.__file__).resolve().parents[1] / "liveview"


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_every_page_script_can_be_read(tmp_path):
    for f in PAGE.glob("*.js"):
        m = tmp_path / (f.stem + ".mjs")
        m.write_text(f.read_text())
        r = subprocess.run(["node", "--check", str(m)], capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, f.name + r.stderr


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_which_way_a_radar_points(tmp_path):
    """From walking paths alone, in the made-up house: right when it says it is sure, and good spots add up."""
    (tmp_path / "locate.mjs").write_text((PAGE / "locate.js").read_text())
    (tmp_path / "t.mjs").write_text("""
import * as L from './locate.mjs'; const floors = JSON.parse(process.argv[2]), out = []; L.gridFor(floors);
let s = 5; const R = () => (s = s * 16807 % 2147483647) / 2147483647;
for (const f of floors) { const H = L.makeHouse(f); for (const w of H.spots.filter((_, i) => i % 5 === 0)) { const real = { x: w.x, y: w.y, turn: w.face + (R() - .5) * 60 }, pts = [];
  const seen = L.covers(H, real).filter(k => H.floor[k]); if (seen.length < 40) continue;
  for (let i = 0; i < 900; i++) { const [x, y] = L.cellAt(seen[Math.floor(R() * seen.length)]), a = real.turn * Math.PI / 180, dx = x + (R() - .5) * .5 - real.x, dy = y + (R() - .5) * .5 - real.y; pts.push([(dx * Math.sin(a) - dy * Math.cos(a)) * 304.8, (dx * Math.cos(a) + dy * Math.sin(a)) * 304.8]); }
  const r = L.aimSure(H, w, pts); out.push([r.sure, L.turnGap(r.turn, real.turn)]); }
  const tips = L.suggest(H, { ...f, spots: [] }), got = t => new Set(t.flatMap(q => L.covers(H, q))).size; if (f === floors[0] && !tips.length || tips.length && L.suggest(H, { ...f, spots: [] }, tips).length >= tips.length || got(tips) < got(tips.slice(1))) throw Error('spots ' + f.id + tips.length); }
console.log(JSON.stringify(out));""")
    r = subprocess.run(["node", str(tmp_path / "t.mjs"), json.dumps(H.read(packed(plan()))["floors"])], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    sure = [gap for ok, gap in got if ok]
    assert sure and all(gap < 20 for gap in sure), got
