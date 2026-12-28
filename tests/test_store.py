import importlib.machinery
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

from cloak.modules import store
from cloak.session_agent import build_command
from conftest import as_user

OVERLAY = Path(__file__).resolve().parents[1] / "os" / "overlay"
HELPER = OVERLAY / "usr/lib/cloak/cloak-store"


@pytest.fixture
def helper(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOAK_STORE_ROOT", str(tmp_path / "root"))
    monkeypatch.setenv("CLOAK_STORE_STATE", str(tmp_path / "state"))
    (tmp_path / "root").mkdir()
    loader = importlib.machinery.SourceFileLoader("cloak_store", str(HELPER))
    loader.path = str(HELPER)
    spec = importlib.util.spec_from_loader("cloak_store", loader)
    m = importlib.util.module_from_spec(spec)
    import sys
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    loader.exec_module(m)
    return m


def test_store_lists_and_requests(client, owner, tmp_path):
    items = {a["id"]: a for a in client.get("/api/v1/apps/store").json()}
    assert set(items) == {"chrome", "home-assistant", "local-ai"} and items["home-assistant"]["state"] == "available"
    assert client.post("/api/v1/apps/store/home-assistant/install").status_code == 202
    req = json.loads((tmp_path / "data/store/requests/home-assistant.json").read_text())
    assert req == {"app": "home-assistant", "action": "install"}
    assert client.post("/api/v1/apps/store/home-assistant/install").status_code == 409     # already waiting
    assert client.post("/api/v1/apps/store/rm-rf/install").status_code == 404
    assert client.post("/api/v1/apps/store/chrome/remove").status_code == 409
    kid = as_user(client, "Sam", "child")
    assert client.post("/api/v1/apps/store/local-ai/install", headers=kid).status_code == 403


def test_helper_only_runs_known_apps(helper, tmp_path):
    ran = []
    helper.ACTIONS = {("chrome", "install"): lambda: ran.append("chrome")}
    helper.NEED_MB = {"chrome": 1}
    q = tmp_path / "state/requests"
    (q / "folder").mkdir(parents=True)
    (q / "a.json").write_text('{"app": "chrome; reboot", "action": "install"}')
    (q / "b.json").write_text("not json")
    (q / "c.json").write_text('["chrome"]')
    (q / "d.json").write_text('{"app": "chrome", "action": "install"}')
    os.symlink("/etc/shadow", q / "e.json")
    helper.sys.argv = ["cloak-store"]
    assert helper.main() == 0
    assert ran == ["chrome"] and list(q.iterdir()) == []
    assert json.loads((tmp_path / "state/status.json").read_text())["chrome"]["state"] == "installed"


def test_helper_reports_failure_and_low_space(helper, tmp_path):
    def boom():
        raise helper.StoreError("No internet")
    helper.ACTIONS = {("chrome", "install"): boom, ("local-ai", "install"): boom}
    helper.NEED_MB = {"chrome": 1, "local-ai": 10 ** 9}
    assert not helper.run_one("chrome", "install") and not helper.run_one("local-ai", "install")
    st = json.loads((tmp_path / "state/status.json").read_text())
    assert st["chrome"] == {"state": "failed", "message": "No internet", "at": st["chrome"]["at"]}
    assert "Not enough space" in st["local-ai"]["message"]


def test_home_assistant_appears_once_added(client, owner, tmp_path, monkeypatch):
    ids = lambda: [a["id"] for a in client.get("/api/v1/apps").json()["cloak"]]
    assert "home-assistant" not in ids()
    assert client.post("/api/v1/media/apps/home-assistant/open").status_code == 409
    mark = tmp_path / "ha"
    mark.write_text("x")
    monkeypatch.setattr(store, "HA_MARK", mark)
    assert "home-assistant" in ids()


def test_agent_opens_home_assistant_only_at_its_own_address(tmp_path):
    which = lambda b: "/usr/bin/" + b if b == "chromium" else None
    ok = build_command("home-assistant", "http://127.0.0.1:8123/", which)
    assert ok and "--app=http://127.0.0.1:8123/" in ok
    assert build_command("home-assistant", "http://192.168.1.9/", which) is None
    assert build_command("youtube", "http://127.0.0.1:8123/", which) is None


def test_missing_tools_are_asked_for_but_are_not_an_app(client, owner, tmp_path):
    s = client.app.state.core.modules["store"]
    s._ask("tools", "install")
    assert "tools" in s._queued() and "tools" not in {a["id"] for a in s.list()}
    assert client.post("/api/v1/apps/store/tools/install").status_code == 404


def test_app_widgets_are_allowed_in_the_layout(client, owner):
    put = lambda v: client.put("/api/v1/system/settings/dashboard.layout", json={"value": v}).status_code
    assert put([{"type": "app:chrome", "size": "s"}, {"type": "app:org.gnome.Maps", "size": "m"}]) == 200
    assert put([{"type": "app:../../x", "size": "s"}]) == 422


def test_task_given_to_someone_shows_up(client, owner):
    as_user(client, "Sam", "adult")
    n = client.app.state.core.modules["notify"]
    n.task_assigned({"title": "Feed the cat", "assigned_to": 2, "by": 1})
    got = client.get("/api/v1/notifications").json()[0]
    assert got["title"] == "New task for Sam" and got["body"] == "Feed the cat\nFrom Alex"


@pytest.mark.parametrize("name,data", [
    ("claude-key.txt", b"sk-ant-api03-abcdefghijklmnopqrstuv\r\n"),
    ("Claude-Key.txt.txt", "sk-ant-api03-abcdefghijklmnopqrstuv".encode("utf-16"))])
def test_key_drop_moves_and_wipes_the_file(tmp_path, name, data):
    src = tmp_path / "stick"
    src.mkdir()
    (src / name).write_bytes(data)
    (src / "boot-latest.txt").write_text("keep me")
    dst = tmp_path / "incoming"
    env = {**os.environ, "CLOAK_KEYDROP_SRC": str(src), "CLOAK_KEYDROP_DST": str(dst)}
    if os.geteuid() == 0:            # no "cloak" user on a development computer
        fake = tmp_path / "bin"
        fake.mkdir()
        (fake / "chown").write_text("#!/bin/sh\n")
        (fake / "chown").chmod(0o755)
        env["PATH"] = f"{fake}:{env['PATH']}"
    subprocess.run(["sh", str(OVERLAY / "usr/lib/cloak/cloak-keydrop")], env=env, check=True)
    assert dst.read_bytes() == data and oct(dst.stat().st_mode & 0o777) == "0o600"
    assert [f.name for f in src.iterdir()] == ["boot-latest.txt"]
