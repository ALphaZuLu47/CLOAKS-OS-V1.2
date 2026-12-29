"""The display session's helpers: Chrome, the clipboard, power."""
import os
import stat
import subprocess
from pathlib import Path

import pytest

from cloak import chrome
from cloak.clipboard import MAX, Clipboard
from cloak.session_agent import share_chrome

OVERLAY = Path(__file__).resolve().parents[1] / "os/overlay"


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """A "Chrome" that writes down how it was started and does what the file "plan" says."""
    b = tmp_path / "chrome"
    b.write_text(f"""#!/bin/sh
[ "$1" = --version ] && {{ cat {tmp_path}/version; exit 0; }}
echo "$@" >> {tmp_path}/calls
echo "last words" >&2
act=$(head -1 {tmp_path}/plan); sed -i 1d {tmp_path}/plan
case "$act" in closing) touch "$XDG_RUNTIME_DIR/cloak-closing"; echo "Fatal Wayland" >&2 ;; screen) echo "Fatal Wayland communication error: Broken pipe." >&2 ;; sleep) exec sleep 5 ;; crash) kill -SEGV $$ ;; term) kill -TERM $$ ;; *) exit 0 ;; esac
""")
    b.chmod(0o755)
    (tmp_path / "version").write_text("Chrome 1\n")
    monkeypatch.setattr(chrome.time, "sleep", lambda s: None)
    monkeypatch.delenv("LABWC_PID", raising=False)
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setenv("CLOAK_BROWSER_RAM", "0")

    def run(plan, *args):
        (tmp_path / "plan").write_text("\n".join(plan) + "\n")
        (tmp_path / "calls").unlink(missing_ok=True)
        code = chrome.Browser(str(b), tmp_path / "profile").run(list(args))
        return code, (tmp_path / "calls").read_text().splitlines()
    run.dir = tmp_path
    return run


def test_chrome_opens_again_after_a_crash(fake, capfd):
    code, calls = fake(["crash", "ok"])
    assert code == 0 and len(calls) == 2
    assert all("--restore-last-session" in c for c in calls)
    assert "--disable-gpu" not in calls[1]                          # one crash doesn't make Chrome slow
    assert "last words" in capfd.readouterr().err
    calls = fake(["crash", "ok"])[1]                                # a second one within the hour does
    assert "--disable-gpu" not in calls[0] and "--disable-gpu" in calls[1]
    (fake.dir / "version").write_text("Chrome 2\n")
    assert "--disable-gpu" not in fake(["ok"])[1][0]                # until Chrome is updated


def test_losing_the_screen_counts_as_a_crash(fake, capfd):
    code, calls = fake(["screen", "ok"])                            # Chrome says 0, "all is well", when this happens
    assert code == 0 and len(calls) == 2 and "lost its connection" in capfd.readouterr().err


def test_chrome_gives_up_after_a_few_crashes(fake):
    code, calls = fake(["crash"] * 9)
    assert code == 1 and len(calls) == 4


def test_web_app_comes_back_as_itself(fake):
    _, calls = fake(["crash", "ok"], "--app=https://open.spotify.com/")
    assert calls[1].endswith("--app=https://open.spotify.com/") and "--restore-last-session" not in calls[1]


def test_changing_mode_is_not_a_crash(fake, monkeypatch):
    assert len(fake(["term"])[1]) == 1
    gone = subprocess.Popen(["true"])
    gone.wait()
    monkeypatch.setenv("LABWC_PID", str(gone.pid))                  # the display session has ended
    assert len(fake(["crash", "ok"])[1]) == 1
    assert not (fake.dir / "profile.crashes").exists()
    monkeypatch.delenv("LABWC_PID")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(fake.dir))
    note = fake.dir / "cloak-closing"
    note.touch()
    os.utime(note, (note.stat().st_mtime - 5,) * 2)
    assert len(fake(["screen", "ok"])[1]) == 2                      # that note was for an earlier Chrome
    assert len(fake(["closing", "ok"])[1]) == 1                     # cloak-session-end closed this one


def test_an_address_opens_in_the_chrome_that_is_running(fake):
    (fake.dir / "profile").mkdir()
    os.symlink(f"host-{os.getpid()}", fake.dir / "profile/SingletonLock")
    assert "--restore-last-session" not in fake(["ok"])[1][0]


def test_clipboard_file_is_private_and_limited(tmp_path):
    c = Clipboard(tmp_path)
    c.save("héllo".encode())
    f = tmp_path / "clipboard"
    assert f.read_text() == "héllo" and stat.S_IMODE(f.stat().st_mode) == 0o600
    c.save(b"")
    c.save(b"x" * (MAX + 1))
    assert f.read_text() == "héllo"
    c.which = lambda b: None                                        # the tools aren't there yet: no harm done
    c.tick()
    assert not c.restored


def test_desktop_menu_uses_the_same_chrome(tmp_path):
    share_chrome(tmp_path, lambda b: None)
    assert not (tmp_path / ".local").exists()
    share_chrome(tmp_path, lambda b: "/usr/bin/" + b)
    assert "Exec=/usr/lib/cloak/cloak-chrome" in (tmp_path / ".local/share/applications/google-chrome.desktop").read_text()


def test_power(client, owner, monkeypatch, tmp_path):
    monkeypatch.setenv("CLOAK_SESSION_DIR", str(tmp_path))
    for bad in ("suspend", "poweroff; rm", ""):
        assert client.post("/api/v1/system/power", json={"action": bad}).status_code == 422
    assert not (tmp_path / "power").exists()
    assert client.post("/api/v1/system/power", json={"action": "restart"}).status_code == 202
    assert (tmp_path / "power").read_text() == "restart\n"
    client.headers.pop("Authorization", None)
    client.headers.pop("authorization", None)
    assert client.post("/api/v1/system/power", json={"action": "poweroff"}).status_code == 401


@pytest.mark.parametrize("ask,does", [("poweroff", "poweroff"), ("restart", "reboot"), ("halt -f", ""), ("poweroff\nx", "")])
def test_power_helper_does_only_two_things(tmp_path, ask, does):
    (tmp_path / "power").write_text(ask + "\n")
    (tmp_path / "systemctl").write_text(f"#!/bin/sh\necho $* > {tmp_path}/did\n")
    (tmp_path / "systemctl").chmod(0o755)
    s = (OVERLAY / "usr/lib/cloak/cloak-power").read_text().replace("/run/cloak/session/power", str(tmp_path / "power"))
    subprocess.run(["sh", "-c", s], env={"PATH": f"{tmp_path}:/usr/bin:/bin"}, check=True)
    assert not (tmp_path / "power").exists()                        # used once
    assert ((tmp_path / "did").read_text().strip() if (tmp_path / "did").exists() else "") == does
