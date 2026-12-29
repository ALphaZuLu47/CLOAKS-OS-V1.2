"""The on-screen keyboard for Chrome and other apps (cloak/osk.py)."""
import pytest

from cloak import osk


@pytest.mark.parametrize("setting,devices,on", [
    ("auto", {"touchscreen": True, "keyboard": True}, True),        # a finger can still tap a field
    ("auto", {"touchscreen": True}, True), ("auto", {}, True),
    ("auto", {"keyboard": True, "mouse": True}, False),
    ("always", {"keyboard": True}, True), ("never", {"touchscreen": True}, False),
])
def test_when_it_comes_up(setting, devices, on):
    assert osk.wanted(setting, devices) is on


class Proc:
    def __init__(self):
        self.code = None

    def poll(self):
        return self.code

    def terminate(self):
        self.code = 0

    def wait(self, t):
        return self.code


@pytest.fixture
def kb(tmp_path, monkeypatch):
    monkeypatch.setattr(osk.inputdev, "detect", lambda: {"touchscreen": True})
    monkeypatch.setattr(osk, "svg_icons", lambda: False)
    k = osk.OnScreenKeyboard(tmp_path, lambda c: k.cmds.append(c) or (0, ""), tmp_path / "home",
                             lambda cmd, **kw: k.made.append(Proc()) or k.made[-1], lambda b: b)
    k.cmds, k.made = [], []
    return k


def test_starts_once_follows_the_setting_and_comes_back(kb, tmp_path, monkeypatch):
    switch = lambda: [c[-1] for c in kb.cmds if c[-2] == "screen-keyboard-enabled"]     # noqa: E731
    kb.tick()
    kb.tick()
    assert len(kb.made) == 1 and switch() == ["true"]
    (tmp_path / "osk").write_text("never\n")
    kb.tick()
    assert switch() == ["true", "false"]
    kb.made[0].code = 1                                             # it crashed
    kb.started -= 10
    kb.tick()
    assert len(kb.made) == 2
    monkeypatch.setattr(osk, "svg_icons", lambda: True)             # its icons were installed
    kb.tick()
    assert len(kb.made) == 3 and kb.made[1].code == 0
    kb.stop()
    assert kb.made[2].code == 0


def test_someones_own_style_is_left_alone(kb, tmp_path):
    f = tmp_path / "home/.config/gtk-3.0/gtk.css"
    kb.style()
    assert "sq_button" in f.read_text()
    f.write_text("window { color: red }")
    kb.style()
    assert f.read_text() == "window { color: red }"


def test_setting_reaches_the_session(client, owner, tmp_path, monkeypatch):
    monkeypatch.setenv("CLOAK_SESSION_DIR", str(tmp_path / "s"))
    assert client.put("/api/v1/system/settings/input.onscreen_keyboard", json={"value": "never"}).status_code == 200
    assert (tmp_path / "s/osk").read_text() == "never\n"
