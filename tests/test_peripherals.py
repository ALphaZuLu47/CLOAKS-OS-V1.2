"""Settings > USB devices and Sound, and what the session tells cloakd about media."""
import json
import os
import struct

from conftest import as_user

from cloak import mediawatch
from cloak.hal import session_env, sound, usb
from cloak.modules import media as media_mod


def usb_device(root, name, vid, pid, maker="", product="", parts=(), cls="00", dev=2, tty="", fixed=False):
    d = root / name
    d.mkdir(parents=True)
    for k, v in {"idVendor": vid, "idProduct": pid, "bDeviceClass": cls, "busnum": "1", "devnum": str(dev), "removable": "fixed" if fixed else "removable",
                 "manufacturer": maker, "product": product}.items():
        if v:
            (d / k).write_text(v + "\n")
    for i, (c, s, p) in enumerate(parts):
        x = d / f"{name}:1.{i}"
        x.mkdir()
        for k, v in {"bInterfaceClass": c, "bInterfaceSubClass": s, "bInterfaceProtocol": p}.items():
            (x / k).write_text(v + "\n")
        if tty:
            (x / tty).mkdir(parents=True)


def test_usb_devices_in_plain_words(tmp_path):
    root, by_id, asound = tmp_path / "usb", tmp_path / "by-id", tmp_path / "asound"
    by_id.mkdir()
    (asound / "card2" / "pcm0c").mkdir(parents=True)
    (asound / "card2" / "usbbus").write_text("001/005\n")
    usb_device(root, "1-1", "1d6b", "0002", cls="09")
    usb_device(root, "1-2", "0c76", "161f", "C-Media", "USB PnP Sound Device", [("01", "01", "00")], dev=5)
    usb_device(root, "1-3", "10c4", "ea60", "Itead", "Sonoff Zigbee 3.0 USB Dongle Plus V2", [("ff", "00", "00")], tty="ttyUSB0")
    usb_device(root, "1-4", "10c4", "ea60", "Silicon Labs", "CP2102N USB to UART Bridge", [("ff", "00", "00")], tty="ttyUSB1")
    usb_device(root, "1-5", "0781", "5581", "SanDisk", "Ultra", [("08", "06", "50")])
    usb_device(root, "1-6", "046d", "c534", "Logitech", "USB Receiver", [("03", "01", "01"), ("03", "01", "02")])
    (by_id / "usb-Zooz_800_Z-Wave_Stick-if00").symlink_to(tmp_path / "ttyUSB1")
    got = {d["id"]: (d["name"], d["what"]) for d in usb.list_devices(root, by_id, asound)}
    assert got == {"1-2": ("USB PnP Sound Device", "Microphone"), "1-3": ("Sonoff Zigbee 3.0 USB Dongle Plus V2", "Zigbee stick"),
                   "1-4": ("CP2102N USB to UART Bridge", "Z-Wave stick"), "1-5": ("SanDisk Ultra", "Drive or memory card"),
                   "1-6": ("USB Receiver", "Keyboard and mouse")}
    assert usb.list_devices(tmp_path / "nothing") == []


def node(i, cls, name, text, **p):
    return {"id": i, "type": "PipeWire:Interface:Node", "info": {"props": {"media.class": cls, "node.name": name, "node.description": text, **p}}}


DUMP = [node(40, "Audio/Sink", "alsa_output.pci-0000_00_1f.3.hdmi-stereo", "HDMI"),
        node(41, "Audio/Source", "alsa_input.usb-C-Media_USB_PnP_Sound_Device-00.mono-fallback", "USB PnP Sound Device Mono"),
        node(42, "Audio/Sink", "bluez_output.90_AA_BB_CC_DD_35.1", "JBL Charge 5", **{"api.bluez5.address": "90:AA:BB:CC:DD:35"}),
        {"id": 7, "type": "PipeWire:Interface:Client", "info": None},
        {"id": 30, "type": "PipeWire:Interface:Metadata", "props": {"metadata.name": "default"},
         "metadata": [{"key": "default.audio.sink", "value": {"name": "alsa_output.pci-0000_00_1f.3.hdmi-stereo"}}]}]


def test_sound_devices():
    d = sound.parse(DUMP)
    assert [(x["name"], x["via"], x["current"]) for x in d["output"]] == [("HDMI", "hdmi", True), ("JBL Charge 5", "bluetooth", False)]
    assert d["output"][1]["address"] == "90:AA:BB:CC:DD:35" and d["input"][0]["via"] == "usb"
    assert sound.loudness(b"\0\0" * 8000) == 0
    assert sound.loudness(struct.pack("<2h", 9000, -9000) * 4000) >= 95
    assert 15 < sound.loudness(struct.pack("<2h", 600, -600) * 4000) < 60
    assert sound.chime()[:4] == b"RIFF"


def test_sound_and_usb_pages(client, owner, tmp_path, monkeypatch):
    done = []
    monkeypatch.setattr(sound, "available", lambda: True)
    monkeypatch.setattr(sound, "devices", lambda: sound.parse(DUMP))
    monkeypatch.setattr(sound, "_run", lambda args, **k: done.append(args) or type("R", (), {"returncode": 0, "stderr": "", "stdout": ""})())
    usb_device(tmp_path, "1-2", "0c76", "161f", "C-Media", "USB PnP Sound Device", [("01", "01", "00")])
    usb_device(tmp_path, "1-3", "10c4", "ea60", "Itead", "Sonoff Zigbee 3.0", [("ff", "00", "00")], tty="ttyUSB0")
    real = usb.list_devices
    monkeypatch.setattr(usb, "list_devices", lambda: real(tmp_path))
    d = {x["id"]: x for x in client.get("/api/v1/system/usb").json()["devices"]}
    assert d["1-2"]["input"] == {"node": DUMP[1]["info"]["props"]["node.name"], "current": False}
    assert d["1-3"]["kind"] == "zigbee" and not d["1-3"]["ok"] and d["1-3"]["status"].startswith("Found")
    put = lambda node: client.put("/api/v1/system/sound", json={"kind": "output", "node": node}).status_code  # noqa: E731
    assert put("bluez_output.90_AA_BB_CC_DD_35.1") == 200 and done[-1] == ["wpctl", "set-default", "42"]
    assert put("gone") == 409
    kid = as_user(client, "Kid", "child")
    assert client.put("/api/v1/system/sound", json={"kind": "output", "node": "x"}, headers=kid).status_code == 403
    assert client.get("/api/v1/system/usb", headers=kid).status_code == 200


# ---- what's playing: the session knows, cloakd asks ----------------------------------------------------------------
def test_players_are_looked_for_in_the_session(tmp_path, monkeypatch):
    for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CLOAK_SESSION_DIR", str(tmp_path))
    run = f"/run/user/{os.getuid()}"
    assert session_env()["XDG_RUNTIME_DIR"] == run and session_env()["DBUS_SESSION_BUS_ADDRESS"] == f"unix:path={run}/bus"
    (tmp_path / "bus").write_text("unix:path=/tmp/dbus-abc,guid=" + "a" * 32)
    assert session_env()["DBUS_SESSION_BUS_ADDRESS"].startswith("unix:path=/tmp/dbus-abc")
    (tmp_path / "bus").write_text("unixexec:path=/bin/sh")                       # an address that would run a program
    assert session_env()["DBUS_SESSION_BUS_ADDRESS"] == f"unix:path={run}/bus"


def test_which_app_is_playing():
    w = lambda app, title: {"app": app, "title": title}  # noqa: E731
    spotify, tab = w("chrome-open.spotify.com__-Default", "Morning Light • Sample Artist"), w("google-chrome", "Morning Light - YouTube - Google Chrome")
    assert media_mod.which_app("Morning Light", [spotify]) == ("spotify", "Spotify")
    assert media_mod.which_app("Morning Light", [w("cloak", "CLOAK"), tab]) == ("youtube", "YouTube")
    assert media_mod.which_app("Something else", [spotify]) == ("spotify", "Spotify")                # the only player open
    assert media_mod.which_app("Something else", [spotify, tab]) == ("", "Chrome")                   # could be either
    assert media_mod.which_app("News", [w("chrome-www.npr.org__-Default", "News live")]) == ("", "npr.org")
    assert media_mod.which_app("X", []) == ("", "Chrome")


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


def test_covers_and_windows_reach_cloakd(client, owner, tmp_path, monkeypatch):
    cover = mediawatch.Path("/tmp") / f".cloak-test-{os.getpid()}"
    cover.write_bytes(PNG)
    url = f"file://{cover}"
    answers = {"wlrctl": (0, "chrome-open.spotify.com__-Default: Morning Light • Sample Artist\n"), "playerctl": (0, url + "\nhttps://x/y.jpg\n")}
    monkeypatch.setenv("CLOAK_SESSION_DIR", str(tmp_path))
    try:
        mediawatch.MediaWatch(tmp_path, lambda cmd: answers[cmd[0]]).tick()
    finally:
        cover.unlink()
    assert json.loads((tmp_path / "windows.json").read_text())[0]["app"] == "chrome-open.spotify.com__-Default"
    monkeypatch.setattr(media_mod, "mpris_players", lambda: media_mod.parse_playerctl(
        f"chromium\tPlaying\tSample Artist\tMorning Light\tFirst\t180000000\t5000000\t{url}\n"))
    now = client.get("/api/v1/media/now").json()["current"]
    assert (now["app"], now["name"], now["title"]) == ("spotify", "Spotify", "Morning Light") and "art_url" not in now
    token = client.headers["Authorization"][7:]
    r = client.get("/api/v1" + now["art"], params={"token": token})
    assert r.content == PNG and r.headers["content-type"] == "image/png"
    assert client.get("/api/v1/media/art/..%2f..%2fetc", params={"token": token}).status_code == 404
    client.headers.pop("Authorization")
    assert client.get("/api/v1" + now["art"]).status_code == 401


def test_only_real_pictures_from_tmp(tmp_path):
    for bad in ("file:///etc/passwd", "file:///tmp/../etc/passwd", "https://x/y.png", "file:///tmp/none"):
        assert mediawatch.picture(bad) is None
    f = mediawatch.Path("/tmp") / f".cloak-test-text-{os.getpid()}"
    f.write_text("not a picture")
    try:
        assert mediawatch.picture(f"file://{f}") is None
    finally:
        f.unlink()


def test_the_same_notification_does_not_pile_up(client, owner):
    say = client.app.state.core.modules["notify"].create
    for _ in range(5):
        say("install", "CLOAK is running from the USB stick", "To keep it on this PC…")
    say("home", "Door open", "Front door")
    say("home", "Door open", "Back door")
    assert [(n["title"], n["body"]) for n in client.get("/api/v1/notifications").json()][:3] == [
        ("Door open", "Back door"), ("Door open", "Front door"), ("CLOAK is running from the USB stick", "To keep it on this PC…")]
    assert len([n for n in client.get("/api/v1/notifications").json() if n["source"] == "install"]) == 1
