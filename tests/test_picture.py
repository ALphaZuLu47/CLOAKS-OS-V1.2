"""The stills of the house for the Live Home widget (home/picture.py)."""
import base64
import io
import json
from pathlib import Path

from PIL import Image

from cloak.home.picture import Picture
from cloak.session_agent import picture_command
from cloak.modules import live as live_mod


def still(size=(40, 30), rgba=(200, 100, 50, 255)):
    b = io.BytesIO()
    Image.new("RGBA", size, rgba).save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


GRID = [0.01, 0, 0.1, 0, 0.01, 0.1, 0, 0, 1]


def body(**kw):
    return {"floor": "down", "aspect": 1.33, "day": still(), "night": still(), "ground": GRID, "head": GRID, "lamps": {"demo:lamp": still(rgba=(255, 255, 255, 120))}, **kw}


def test_stills_are_taken_once_and_served(client, owner, tmp_path, monkeypatch):
    lv = client.app.state.core.modules["live"] if hasattr(client.app.state, "core") else None
    monkeypatch.setenv("CLOAK_SESSION_DIR", str(tmp_path))
    assert client.get("/api/v1/live/picture").json() == {"ready": False}                 # no house yet
    lv.rev = "abc"
    monkeypatch.setattr(client.app.state.core.modules["media"], "browsers", lambda: {"chrome": "/usr/bin/google-chrome", "chromium": None})
    client.get("/api/v1/live/picture")
    client.get("/api/v1/live/picture")
    asked = [json.loads(f.read_text()) for f in (tmp_path / "launch").glob("*.json")]
    assert len(asked) == 1 and asked[0]["app"] == "live-picture"                         # not once for every look at it
    url = asked[0]["url"]
    code, ticket = url.split("picture=")[1].split("#t=")
    cmd = picture_command(url, Path("/x"), which=lambda b: "/usr/bin/" + b if b == "google-chrome" else None)
    assert cmd[-1] == url and "--headless=new" in cmd
    assert picture_command("https://example.com/", Path("/x"), which=lambda b: b) is None

    page = client.post("/api/v1/live/session", json={"ticket": ticket}).json()["token"]
    me = {"Authorization": f"Bearer {page}"}
    assert client.get("/api/v1/home", headers=me).status_code == 200
    assert client.put("/api/v1/system/settings/live.mode", json={"value": "away"}, headers=me).status_code == 403      # it may only look
    put = lambda c, b: client.put("/api/v1/live/picture", params={"code": c}, json=b, headers=me).status_code  # noqa: E731
    assert put("x" * 32, body()) == 400
    assert put(code, body(day="data:image/png;base64,AAAA")) == 400
    assert put(code, body(ground=[1, 2])) == 400
    assert put(code, body()) == 204
    assert client.get("/api/v1/home", headers=me).status_code == 401                     # its sign-in ends with the job
    assert put(code, body()) == 401 and (tmp_path / "picture.done").exists()

    m = client.get("/api/v1/live/picture").json()
    assert m["ready"] and m["current"] and m["lamps"] == {"demo:lamp": 0}
    token = client.headers["Authorization"][7:]
    r = client.get("/api/v1/live/picture/lamp0", params={"token": token, "c": "ff8000"})
    assert Image.open(io.BytesIO(r.content)).getpixel((5, 5)) == (255, 128, 0, 120)
    assert client.get("/api/v1/live/picture/day", params={"token": token}).status_code == 200
    assert client.get("/api/v1/live/picture/about", params={"token": token}).status_code == 404
    assert client.get("/api/v1/live/picture/day", params={"token": "nope"}).status_code == 401
    lv.remove_house()
    assert not lv.picture.dir.exists() and client.get("/api/v1/live/picture").json() == {"ready": False}


def test_new_stills_when_lamps_move_and_a_rest_after_failing(tmp_path):
    light = [{"id": "a", "room": "Kitchen"}]
    k1, k2 = Picture.key("r", light, {}), Picture.key("r", light, {"a": {"floor": "down", "x": 1, "y": 2, "h": 2}})
    assert k1 != k2 and k1 == Picture.key("r", light, {}) and k1 != Picture.key("r2", light, {})
    p = Picture(tmp_path / "picture")
    assert p.due(k1, 1000)
    p.begin(k1)
    p.until = 1100
    assert not p.due(k1, 1050)                 # still working on it
    assert not p.due(k1, 1101)                 # never came back: wait before the next try
    assert not p.due(k1, 1150) and p.due(k1, 1101 + 121)
    p.code, p.meta = "", {"key": k1}
    assert not p.due(k1, 5000) and not p.due(k2, 5000) and p.due(k2, 5010)     # a moved lamp: once things settle
    assert live_mod.Picture is Picture
