"""Updates: signed bundles, the root installer (install, health check, automatic undo,
rollback), and cloakd's side (channel, download, upload, notifications)."""
import base64
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path

import httpx
import pytest

from conftest import as_user
from cloak import update_core as uc

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    d = tmp_path_factory.mktemp("keys")
    pem, pub = uc.generate_key()
    (d / "dev.pub").write_text(pub)
    return pem, d


@pytest.fixture(scope="module")
def bundles(keys, tmp_path_factory):
    pem, _ = keys
    out = tmp_path_factory.mktemp("dist")
    return {v: uc.build_bundle(REPO, v, pem, out, notes=f"Notes for {v}") for v in ("0.1.1", "0.1.2")}


def test_bundle_signed_and_checked(keys, bundles, tmp_path):
    pem, kdir = keys
    m, payload = uc.verify_bundle(bundles["0.1.1"], kdir)
    assert m["version"] == "0.1.1" and m["notes"] == "Notes for 0.1.1"
    with tarfile.open(fileobj=io.BytesIO(payload)) as t:
        names = t.getnames()
    assert "python/cloak/__main__.py" in names and "python/cloak/VERSION" in names and "shell/Main.qml" in names
    assert "system/etc/systemd/system/cloakd.service" in names and "system/usr/lib/cloak/updater/update_core.py" in names
    assert not any("__pycache__" in n or n.startswith("system/etc/nftables") for n in names)   # only allowed system files

    # someone else's key
    other = tmp_path / "other"
    other.mkdir()
    (other / "x.pub").write_text(uc.generate_key()[1])
    with pytest.raises(uc.UpdateError, match="trusts"):
        uc.verify_bundle(bundles["0.1.1"], other)
    # tampered payload
    bad = tmp_path / "bad.cloakupdate"
    with tarfile.open(bundles["0.1.1"]) as src, tarfile.open(bad, "w") as dst:
        for mem in src.getmembers():
            data = src.extractfile(mem).read()
            if mem.name == "payload.tar.gz":
                data = data[:-10] + b"0123456789"
            mem.size = len(data)
            dst.addfile(mem, io.BytesIO(data))
    with pytest.raises(uc.UpdateError, match="damaged"):
        uc.verify_bundle(bad, kdir)
    with pytest.raises(uc.UpdateError, match="not a CLOAK update"):
        (tmp_path / "junk.cloakupdate").write_text("hello")
        uc.verify_bundle(tmp_path / "junk.cloakupdate", kdir)
    with pytest.raises(uc.UpdateError):
        uc.build_bundle(REPO, "1.0-beta", pem, tmp_path)


def _payload(entries):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, kind in entries:
            info = tarfile.TarInfo(name)
            if kind == "link":
                info.type, info.linkname = tarfile.SYMTYPE, "/etc/shadow"
                t.addfile(info)
            else:
                info.size = 2
                t.addfile(info, io.BytesIO(b"hi"))
    return buf.getvalue()


@pytest.mark.parametrize("name,kind,msg", [
    ("../../etc/passwd", "file", "unsafe"), ("/etc/passwd", "file", "unsafe"),
    ("python/cloak/x", "link", "links"), ("system/etc/shadow", "file", "can't change"),
    ("system/etc/cloak/update-keys/evil.pub", "file", "can't change"), ("boot/vmlinuz", "file", "unexpected"),
])
def test_unpacking_refuses_unsafe_files(tmp_path, name, kind, msg):
    with pytest.raises(uc.UpdateError, match=msg):
        uc.safe_extract(_payload([("python/cloak/__main__.py", "file"), (name, kind)]), tmp_path)


def test_versions():
    assert uc.newer("0.1.10", "0.1.9") and uc.newer("0.2", "0.1.99") and not uc.newer("0.1.0", "0.1")
    with pytest.raises(uc.UpdateError):
        uc.parse_version("v1")


# ---------------------------------------------------------------------------
# The installer, on a pretend system
# ---------------------------------------------------------------------------
class FakeSystem:
    def __init__(self, root: Path, good: set[str]):
        self.root, self.good, self.calls, self.apt_ok, self.installed_pkgs = root, good, [], True, {"python3"}

    def run(self, cmd):
        self.calls.append(cmd)
        if cmd[:2] == ["dpkg-query", "-W"]:
            return (0, "") if cmd[-1] in self.installed_pkgs else (1, "")
        if cmd[:2] == ["apt-get", "install"]:
            if self.apt_ok:
                self.installed_pkgs.update(c for c in cmd[2:] if not c.startswith("-"))
                return 0, ""
            return 100, "E: Unable to locate package"
        if cmd == ["systemctl", "restart", "cloakd.service"] and (self.root / "opt" / "current").resolve().name != "0.1.0":
            # a newer version migrates the database when it starts
            db = sqlite3.connect(self.root / "data" / "cloak.db")
            db.execute("CREATE TABLE IF NOT EXISTS new_feature (x)")
            db.commit()
            db.close()
        return 0, ""

    def healthy(self, version):
        return version in self.good


def make_system(tmp_path, keys, good):
    _, kdir = keys
    paths = uc.Paths(base=tmp_path / "opt", state=tmp_path / "data" / "updates", data=tmp_path / "data", keys=kdir, sysroot=tmp_path / "root")
    paths.data.mkdir(parents=True)
    first = paths.releases / "0.1.0" / "python" / "cloak"
    first.mkdir(parents=True)
    (first / "__main__.py").write_text("")
    (first / "VERSION").write_text("0.1.0\n")
    paths.current.symlink_to("releases/0.1.0")
    unit = paths.sysroot / "etc/systemd/system/cloakd.service"
    unit.parent.mkdir(parents=True)
    unit.write_text("old unit\n")
    db = sqlite3.connect(paths.data / "cloak.db")
    db.execute("CREATE TABLE settings (k, v)")
    db.execute("INSERT INTO settings VALUES ('theme', 'luxury')")
    db.commit()
    db.close()
    fs = FakeSystem(tmp_path, good)
    return uc.Installer(paths=paths, run=fs.run, healthy=fs.healthy, sleep=lambda s: None, health_seconds=6), fs


def tables(inst):
    db = sqlite3.connect(inst.paths.data / "cloak.db")
    t = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    theme = db.execute("SELECT v FROM settings").fetchone()[0]
    db.close()
    return t, theme


def test_install_switches_release_and_restarts(tmp_path, keys, bundles):
    inst, fs = make_system(tmp_path, keys, good={"0.1.1"})
    r = inst.install(bundles["0.1.1"])
    assert r == {"ok": True, "version": "0.1.1"}
    assert inst.current_version() == "0.1.1" and inst.installed() == ["0.1.0", "0.1.1"]
    assert (inst.paths.current / "shell" / "Main.qml").exists()
    unit = (inst.paths.sysroot / "etc/systemd/system/cloakd.service").read_text()
    assert "PYTHONPATH=/opt/cloak/current/python" in unit
    assert (inst.paths.sysroot / "usr/lib/cloak/updater/update_core.py").exists()
    assert ["systemctl", "daemon-reload"] in fs.calls and ["systemctl", "restart", "cloak-session.service"] in fs.calls
    st = json.loads((inst.paths.state / "status.json").read_text())
    assert st["state"] == "done" and st["version"] == "0.1.1" and st["previous"] == "0.1.0" and st["notes"] == "Notes for 0.1.1"
    assert tables(inst) == ({"settings", "new_feature"}, "luxury")        # your data stays
    assert json.loads((inst.paths.state / "history.json").read_text())[0]["result"] == "installed"
    # the same version again, or an older one, is refused
    assert inst.install(bundles["0.1.1"])["ok"] is False
    # and on to the next one, keeping at most 3 releases
    fs.good.add("0.1.2")
    assert inst.install(bundles["0.1.2"])["ok"] and inst.installed() == ["0.1.0", "0.1.1", "0.1.2"]


def test_broken_update_is_undone(tmp_path, keys, bundles):
    inst, fs = make_system(tmp_path, keys, good={"0.1.0"})            # 0.1.1 never comes up healthy
    r = inst.install(bundles["0.1.1"])
    assert r["ok"] is False and r["rolled_back"] and "didn't come back" in r["message"]
    assert inst.current_version() == "0.1.0"
    assert (inst.paths.sysroot / "etc/systemd/system/cloakd.service").read_text() == "old unit\n"
    assert not (inst.paths.sysroot / "usr/lib/cloak/updater/update_core.py").exists()   # files it added are removed
    assert tables(inst) == ({"settings"}, "luxury")                     # the database is as it was
    st = json.loads((inst.paths.state / "status.json").read_text())
    assert st["state"] == "rolled_back" and st["attempted"] == "0.1.1" and st["version"] == "0.1.0"


def test_screen_must_start(tmp_path, keys, bundles):
    inst, fs = make_system(tmp_path, keys, good={"0.1.1", "0.1.0"})
    run = fs.run
    fs.run = lambda cmd: (3, "") if cmd[:2] == ["systemctl", "is-active"] and inst.current_version() == "0.1.1" else run(cmd)
    inst.run = fs.run
    r = inst.install(bundles["0.1.1"])
    assert r["rolled_back"] and r["message"] == "the screen didn't start" and inst.current_version() == "0.1.0"


def test_new_packages_and_rollback_by_hand(tmp_path, keys, bundles):
    pem, kdir = keys
    with_pkg = uc.build_bundle(REPO, "0.1.3", pem, tmp_path / "d", apt=["wlr-randr"])
    inst, fs = make_system(tmp_path, keys, good={"0.1.0", "0.1.3"})
    fs.apt_ok = False
    r = inst.install(with_pkg)
    assert r == {"ok": False, "message": "couldn't install wlr-randr"} and inst.current_version() == "0.1.0"
    assert ["systemctl", "stop", "cloakd.service"] not in fs.calls      # nothing was touched
    fs.apt_ok = True
    assert inst.install(with_pkg)["ok"] and "wlr-randr" in fs.installed_pkgs
    r = inst.rollback()
    assert r == {"ok": True, "version": "0.1.0"} and inst.current_version() == "0.1.0"
    assert (inst.paths.sysroot / "etc/systemd/system/cloakd.service").read_text() == "old unit\n"
    assert tables(inst)[0] == {"settings"}


def test_requests_from_cloakd(tmp_path, keys, bundles):
    inst, fs = make_system(tmp_path, keys, good={"0.1.1"})
    inc = inst.paths.state / "incoming"
    inc.mkdir(parents=True)
    (inc / bundles["0.1.1"].name).write_bytes(bundles["0.1.1"].read_bytes())
    # cloakd can only name a file in its own incoming folder
    (inst.paths.state / "request.json").write_text(json.dumps({"action": "install", "file": "../../../" + bundles["0.1.1"].name}))
    assert inst.handle_request()["ok"] and inst.current_version() == "0.1.1"
    assert not (inst.paths.state / "request.json").exists()
    (inst.paths.state / "request.json").write_text(json.dumps({"action": "install", "file": "/etc/passwd"}))
    assert inst.handle_request() == {"ok": False, "message": "bad request"}


def test_release_tool(tmp_path):
    tool = [sys.executable, str(REPO / "tools" / "cloak-release.py")]
    assert subprocess.run(tool + ["keygen", "--out", str(tmp_path)], capture_output=True).returncode == 0
    assert oct((tmp_path / "cloak-signing-key.pem").stat().st_mode)[-3:] == "600"
    assert subprocess.run(tool + ["keygen", "--out", str(tmp_path)], capture_output=True).returncode == 1   # never overwrites
    r = subprocess.run(tool + ["build", "--version", "0.2.0", "--key", str(tmp_path / "cloak-signing-key.pem"), "--notes", "Hi", "--out", str(tmp_path / "dist")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    b = Path(r.stdout.strip())
    r = subprocess.run(tool + ["channel", str(b), "--url", "https://example.com/" + b.name, "--out", str(tmp_path / "latest.json")], capture_output=True, text=True)
    e = json.loads((tmp_path / "latest.json").read_text())
    assert e["version"] == "0.2.0" and e["sha256"] == hashlib.sha256(b.read_bytes()).hexdigest()
    kdir = tmp_path / "k"
    kdir.mkdir()
    (kdir / "a.pub").write_text((tmp_path / "cloak-signing-key.pub").read_text())
    assert uc.verify_bundle(b, kdir)[0]["notes"] == "Hi"


# ---------------------------------------------------------------------------
# cloakd: Settings › Updates
# ---------------------------------------------------------------------------
@pytest.fixture
def upd(client, owner, keys, tmp_path):
    u = client.app.state.core.modules["updates"]
    u.keys = keys[1]
    u.base = tmp_path / "opt"
    return u


def test_channel_download_and_install(client, owner, upd, bundles, upstream):
    data = bundles["0.1.2"].read_bytes()
    entry = uc.channel_entry(bundles["0.1.2"], "https://updates.example.com/cloak-0.1.2.cloakupdate")
    upstream.on("updates.example.com", lambda req: httpx.Response(200, json=entry) if req.url.path == "/latest.json" else httpx.Response(200, content=data))
    s = client.get("/api/v1/system/updates").json()
    assert s["current"] == "0.1.0" and s["available"] is None and s["keys"] == 1
    assert client.put("/api/v1/system/settings/updates.channel_url", json={"value": "http://updates.example.com/latest.json"}).status_code == 422
    client.put("/api/v1/system/settings/updates.channel_url", json={"value": "https://updates.example.com/latest.json"})
    s = client.post("/api/v1/system/updates/check").json()
    assert s["available"]["version"] == "0.1.2" and s["available"]["notes"] == "Notes for 0.1.2"
    r = client.post("/api/v1/system/updates/install")
    assert r.status_code == 202 and r.json()["version"] == "0.1.2"
    req = json.loads((upd.state / "request.json").read_text())
    assert req == {"action": "install", "file": "cloak-0.1.2.cloakupdate", "version": "0.1.2"}
    assert (upd.state / "incoming" / "cloak-0.1.2.cloakupdate").read_bytes() == data
    assert client.get("/api/v1/system/updates").json()["busy"]
    assert client.post("/api/v1/system/updates/install").status_code == 409


def test_bad_download_and_upload(client, owner, upd, bundles, upstream, tmp_path):
    entry = uc.channel_entry(bundles["0.1.2"], "https://updates.example.com/x.cloakupdate")
    upstream.on("updates.example.com", lambda req: httpx.Response(200, json=entry) if req.url.path == "/latest.json" else httpx.Response(200, content=b"evil"))
    client.put("/api/v1/system/settings/updates.channel_url", json={"value": "https://updates.example.com/latest.json"})
    client.post("/api/v1/system/updates/check")
    r = client.post("/api/v1/system/updates/install")
    assert r.status_code == 422 and "checksum" in r.json()["detail"]
    assert not (upd.state / "request.json").exists()
    # upload from a PC: checked before anything happens
    r = client.post("/api/v1/system/updates/upload", files={"file": ("x.cloakupdate", b"not an update")})
    assert r.status_code == 422
    r = client.post("/api/v1/system/updates/upload", files={"file": ("u.cloakupdate", bundles["0.1.1"].read_bytes())})
    assert r.status_code == 202 and r.json() == {"version": "0.1.1", "notes": "Notes for 0.1.1", "installing": True}
    assert json.loads((upd.state / "request.json").read_text())["file"] == "cloak-0.1.1.cloakupdate"


def test_permissions_and_rollback(client, owner, upd, bundles):
    adult = as_user(client, "Jo", "adult")
    assert client.get("/api/v1/system/updates", headers=adult).status_code == 200
    for path in ("check", "install", "rollback"):
        assert client.post(f"/api/v1/system/updates/{path}", headers=adult).status_code == 403
    assert client.post("/api/v1/system/updates/upload", files={"file": ("u", bundles["0.1.1"].read_bytes())}, headers=adult).status_code == 403
    assert client.put("/api/v1/system/settings/updates.mode", json={"value": "night"}, headers=adult).status_code == 403
    assert client.put("/api/v1/system/settings/updates.mode", json={"value": "sometimes"}).status_code == 422
    assert client.post("/api/v1/system/updates/rollback").status_code == 409        # nothing older installed
    for v in ("0.0.9", "0.1.0"):
        (upd.base / "releases" / v).mkdir(parents=True)
    s = client.get("/api/v1/system/updates").json()
    assert s["can_rollback"] and s["rollback_to"] == "0.0.9"
    assert client.post("/api/v1/system/updates/rollback").json() == {"version": "0.0.9"}
    assert json.loads((upd.state / "request.json").read_text()) == {"action": "rollback"}


def test_result_is_announced_once(client, owner, upd):
    upd.state.mkdir(parents=True, exist_ok=True)
    (upd.state / "status.json").write_text(json.dumps({"state": "rolled_back", "version": "0.1.0", "attempted": "0.1.1", "message": "the screen didn't start"}))
    upd.announce_result()
    upd.announce_result()
    n = [x for x in client.get("/api/v1/notifications").json() if x["source"] == "updates"]
    assert len(n) == 1 and n[0]["title"] == "Update didn't work, so CLOAK went back" and "screen didn't start" in n[0]["body"]
