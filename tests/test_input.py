"""Keyboard, mouse and touchscreen detection (cloak/inputdev.py) and its setting."""
from cloak import inputdev

POWER = '''I: Bus=0019 Vendor=0000 Product=0001 Version=0000
N: Name="Power Button"
H: Handlers=kbd event0
B: PROP=0
B: EV=3
B: KEY=10000000000000 0'''
KEYBOARD = '''I: Bus=0011 Vendor=0001 Product=0001 Version=ab41
N: Name="AT Translated Set 2 keyboard"
H: Handlers=sysrq kbd leds event3
B: PROP=0
B: EV=120013
B: KEY=402000000 3803078f800d001 feffffdfffefffff fffffffffffffffe
B: MSC=10
B: LED=7'''
HEADSET = '''I: Bus=0003 Vendor=1532 Product=0527 Version=0111
N: Name="Razer Kraken Consumer Control"
H: Handlers=kbd event7
B: PROP=0
B: EV=13
B: KEY=1000000000007 ff00000000000000 0
B: MSC=10'''
MOUSE = '''I: Bus=0003 Vendor=046d Product=c077 Version=0111
N: Name="Logitech USB Optical Mouse"
H: Handlers=mouse0 event5
B: PROP=0
B: EV=17
B: KEY=ffff0000 0 0 0 0
B: REL=1943
B: MSC=10'''
TOUCHPAD = '''I: Bus=0011 Vendor=0002 Product=0007 Version=01b1
N: Name="SynPS/2 Synaptics TouchPad"
H: Handlers=mouse1 event6
B: PROP=5
B: EV=b
B: KEY=e520 10000 0 0 0 0
B: ABS=660800011000003'''
TOUCHSCREEN = '''I: Bus=0003 Vendor=0eef Product=c000 Version=0111
N: Name="ILITEK ILITEK-TP"
H: Handlers=mouse2 event8
B: PROP=2
B: EV=b
B: KEY=400 0 0 0 0 0
B: ABS=260800000000003'''


def write(tmp_path, *blocks):
    p = tmp_path / "devices"
    p.write_text("\n\n".join(blocks) + "\n\n")
    return p


def test_tells_devices_apart(tmp_path):
    got = inputdev.detect(write(tmp_path, POWER, KEYBOARD, HEADSET, MOUSE, TOUCHPAD, TOUCHSCREEN))
    kinds = {d["name"]: d["kind"] for d in got["devices"]}
    assert kinds == {"AT Translated Set 2 keyboard": "keyboard", "Logitech USB Optical Mouse": "mouse",
                     "SynPS/2 Synaptics TouchPad": "touchpad", "ILITEK ILITEK-TP": "touchscreen"}
    assert got["keyboard"] and got["mouse"] and got["touchscreen"]


def test_touch_only_and_nothing(tmp_path):
    # A wall-mounted touch panel: only the touchscreen and buttons that aren't keyboards
    got = inputdev.detect(write(tmp_path, POWER, HEADSET, TOUCHSCREEN))
    assert (got["keyboard"], got["mouse"], got["touchscreen"]) == (False, False, True)
    # A laptop's touchpad counts as a mouse
    assert inputdev.detect(write(tmp_path, TOUCHPAD))["mouse"]
    assert inputdev.detect(tmp_path / "missing") == {"keyboard": False, "mouse": False, "touchscreen": False, "devices": []}


def test_input_api_and_setting(client, owner, tmp_path, monkeypatch):
    monkeypatch.setattr(inputdev, "DEVICES", write(tmp_path, KEYBOARD, MOUSE))
    client.headers.pop("Authorization", None)                                     # the sign-in screen asks too
    got = client.get("/api/v1/system/input").json()
    assert got["keyboard"] and got["mouse"] and not got["touchscreen"]


def test_onscreen_keyboard_setting(client, owner):
    assert client.get("/api/v1/system/settings").json()
    assert client.put("/api/v1/system/settings/input.onscreen_keyboard", json={"value": "never"}).json()["value"] == "never"
    assert client.put("/api/v1/system/settings/input.onscreen_keyboard", json={"value": "sometimes"}).status_code == 422
