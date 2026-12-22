"""Screen resolution and size: automatic choice, manual override, confirm-or-undo."""
import json
import time

from conftest import as_user
from cloak import display as D


def screen(name, w, h, mm, modes=None, current=None, scale=1.0):
    modes = modes or [(w, h, 60.0, True)]
    cur = current or modes[0][:2]
    return {"name": name, "make": "Acme", "model": "Screen", "enabled": True, "scale": scale,
            "physical_size": {"width": mm[0], "height": mm[1]},
            "modes": [{"width": a, "height": b, "refresh": r, "preferred": p, "current": (a, b) == tuple(cur)} for a, b, r, p in modes]}


def auto(o):
    outs = D.outputs_from_wlr_randr([o])
    return D.resolve(outs, "auto", "auto")


def test_auto_size_for_common_screens():
    tv = auto(screen("HDMI-A-1", 3840, 2160, (1210, 680)))                 # 55" 4K TV
    assert (tv["width"], tv["scale"], tv["logical"]) == (3840, 2.0, [1920, 1080])
    mon = auto(screen("DP-1", 3840, 2160, (597, 336)))                      # 27" 4K monitor
    assert mon["scale"] == 1.25
    laptop = auto(screen("eDP-1", 2560, 1600, (286, 179)))                  # 13" laptop
    assert laptop["scale"] == 2.0 and laptop["logical"] == [1280, 800]
    hd = auto(screen("HDMI-A-1", 1920, 1080, (527, 296)))                   # 24" 1080p
    assert hd["scale"] == 1.0
    small = auto(screen("DSI-1", 1280, 800, (155, 97)))                     # 7" touchscreen
    assert small["scale"] == 1.0 and small["logical"] == [1280, 800]       # never too cramped for the layout
    proj = auto(screen("HDMI-A-1", 1920, 1080, (0, 0)))                     # projector: no size in its EDID
    assert proj["scale"] == 1.0


def test_portrait_auto_size():
    o = D.outputs_from_wlr_randr([screen("DP-1", 1920, 1080, (527, 296))])  # 24" 1080p on its side
    t = D.resolve(o, "auto", "auto", "portrait")
    assert t["transform"] == "90" and t["scale"] == 1.0 and t["logical"] == [1080, 1920]
    o = D.outputs_from_wlr_randr([screen("DP-1", 3840, 2160, (597, 336))])  # 27" 4K standing up
    assert D.resolve(o, "auto", "auto", "portrait-flipped")["logical"] == [1728, 3072]


def test_resolution_choice():
    o = D.outputs_from_wlr_randr([screen("HDMI-A-1", 3840, 2160, (1210, 680),
                                         modes=[(3840, 2160, 30.0, True), (3840, 2160, 60.0, True), (1920, 1080, 60.0, False), (1280, 720, 60.0, False)])])
    assert D.resolve(o, "auto", "auto")["refresh"] == 60.0                  # preferred, fastest
    t = D.resolve(o, "1920x1080", "auto")
    assert (t["width"], t["scale"]) == (1920, 1.0)
    assert D.resolve(o, "3840x2160@30", 1.5)["refresh"] == 30.0
    assert D.resolve(o, "5120x2880", "auto")["width"] == 3840               # not offered: stays native
    assert D.wlr_randr_args(D.resolve(o, "auto", 1.5)) == ["wlr-randr", "--output", "HDMI-A-1", "--mode", "3840x2160@60Hz", "--scale", "1.5", "--transform", "normal"]


class FakeScreen:
    """Plays wlr-randr for the session agent."""

    def __init__(self, o):
        self.o, self.calls = o, []

    def __call__(self, cmd):
        self.calls.append(cmd)
        if cmd == ["wlr-randr", "--json"]:
            return 0, json.dumps([self.o])
        mode, scale = cmd[cmd.index("--mode") + 1], float(cmd[cmd.index("--scale") + 1])
        self.o["transform"] = cmd[cmd.index("--transform") + 1]
        w, h = map(int, mode.split("@")[0].split("x"))
        for m in self.o["modes"]:
            m["current"] = (m["width"], m["height"]) == (w, h)
        self.o["scale"] = scale
        return 0, ""


def test_settings_apply_and_undo_unconfirmed_change(client, owner, tmp_path):
    sdir = tmp_path / "session"
    tv = FakeScreen(screen("HDMI-A-1", 3840, 2160, (1210, 680), modes=[(3840, 2160, 60.0, True), (1920, 1080, 60.0, False)]))
    agent = D.DisplayAgent(sdir, tv)
    agent.tick()
    assert tv.o["scale"] == 2.0                                              # Auto: the TV looks like 1080p
    st = client.get("/api/v1/system/display").json()
    assert st["detected"] and st["effective"]["scale"] == 2.0 and st["resolutions"] == ["3840x2160", "1920x1080"]
    assert st["screen"]["inches"] == 54.6

    # change the size by hand and keep it
    r = client.put("/api/v1/system/settings/display.scale", json={"value": 1.5}).json()
    tok = r["confirm"]["token"]
    agent.tick()
    assert tv.o["scale"] == 1.5
    assert client.get("/api/v1/system/display").json()["pending"]["seconds_left"] > 10
    assert client.post("/api/v1/system/display/confirm", json={"token": tok}).status_code == 200
    assert client.get("/api/v1/system/display").json()["pending"] is None

    # a resolution nobody confirms is undone, and the setting goes back too
    r = client.put("/api/v1/system/settings/display.resolution", json={"value": "1920x1080"}).json()
    agent.tick()
    assert [m for m in tv.o["modes"] if m["current"]][0]["width"] == 1920
    d = json.loads((sdir / "display.json").read_text())
    d["deadline"] = time.time() - 1                                          # 15 seconds pass
    (sdir / "display.json").write_text(json.dumps(d))
    agent.tick()
    assert [m for m in tv.o["modes"] if m["current"]][0]["width"] == 3840 and tv.o["scale"] == 1.5
    st = client.get("/api/v1/system/display").json()
    assert st["resolution"] == "auto" and st["scale"] == 1.5
    assert client.post("/api/v1/system/display/confirm", json={"token": r["confirm"]["token"]}).status_code == 409
    n = len(tv.calls)
    agent.tick()
    assert len(tv.calls) == n + 1                                            # just reads; nothing to change

    # turn a monitor on its side
    r = client.put("/api/v1/system/settings/display.rotation", json={"value": "portrait"}).json()
    agent.tick()
    assert tv.o["transform"] == "90"
    client.post("/api/v1/system/display/confirm", json={"token": r["confirm"]["token"]})
    st = client.get("/api/v1/system/display").json()
    assert st["effective"]["portrait"] and st["effective"]["logical"] == [1440, 2560]   # 1.5 by hand, standing up
    r = client.put("/api/v1/system/settings/display.rotation", json={"value": "landscape-flipped"}).json()
    agent.tick()
    assert tv.o["transform"] == "180"
    assert client.post("/api/v1/system/display/revert", json={"token": r["confirm"]["token"]}).status_code == 200   # "Go back"
    agent.tick()
    assert tv.o["transform"] == "90" and client.get("/api/v1/system/display").json()["rotation"] == "portrait"
    client.put("/api/v1/system/settings/display.rotation", json={"value": "landscape"})
    agent.tick()
    assert tv.o["transform"] == "normal"

    # back to Auto
    client.put("/api/v1/system/settings/display.scale", json={"value": "auto"})
    agent.tick()
    assert tv.o["scale"] == 2.0


def test_validation_and_permissions(client, owner):
    bad = [("display.rotation", "sideways"), ("display.resolution", "big"), ("display.resolution", "1920x1080@"), ("display.scale", 5), ("display.scale", True), ("display.text_size", 3)]
    for k, v in bad:
        assert client.put(f"/api/v1/system/settings/{k}", json={"value": v}).status_code == 422, (k, v)
    assert client.put("/api/v1/system/settings/display.scale", json={"value": 1.3}).json()["value"] == 1.25
    assert client.put("/api/v1/system/settings/display.text_size", json={"value": 1.15}).json()["value"] == 1.15
    st = client.get("/api/v1/system/display").json()
    assert st["detected"] is False and st["effective"] is None               # no screen in the test machine
    guest = as_user(client, "Guest", "guest")
    assert client.put("/api/v1/system/settings/display.scale", json={"value": 2}, headers=guest).status_code == 403
