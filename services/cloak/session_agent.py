"""cloak-session-agent: runs inside the display session and opens app windows.

cloakd is a system service with no access to the screen, so when someone taps
Spotify (or asks the assistant to open it), cloakd drops a request into
/run/cloak/session/launch/. This agent, started by the session, picks it up and:

* brings the app's window forward if it is already open (music keeps playing), or
* starts Google Chrome (or Chromium for sites that don't need DRM) in app mode with
  CLOAK's own browser profile.

It also sets the screen's resolution and size (cloak/display.py) and carries what was
copied from one mode to the other (cloak/clipboard.py). It ends with its display session.

It accepts only the apps cloakd knows about and only https:// URLs (plus Home Assistant on this device), so a stray file
in the queue can't launch arbitrary programs.

"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

from cloak.browser_profile import Profile
from cloak.chrome import compositor_alive, profile_dir
from cloak.clipboard import Clipboard
from cloak.display import DisplayAgent
from cloak.osk import OnScreenKeyboard

# Home Assistant is the one app served by this device itself, so it's the one http:// address allowed
LOCAL_URLS = {"home-assistant": "http://127.0.0.1:8123/"}
# Live Home (modules/live.py) is CLOAK's own page. Its address carries a one-time code that signs the window in.
LIVE_HOME = "live-home"
LIVE_URL = re.compile(r"http://127\.0\.0\.1:\d{2,5}/live/(#t=[\w-]{20,80})?")
ALLOWED = {"spotify", "apple-music", "youtube", "chrome", LIVE_HOME, *LOCAL_URLS}
DRM_APPS = {"spotify", "apple-music"}
RUNNER = "/usr/lib/cloak/cloak-chrome"       # starts the browser, see cloak/chrome.py


def browser_for(app: str, which=shutil.which) -> str | None:
    chrome = next((b for b in ("google-chrome-stable", "google-chrome") if which(b)), None)
    if chrome:
        return chrome
    if app in DRM_APPS:
        return None
    return next((b for b in ("chromium", "chromium-browser") if which(b)), None)


def app_id_for(url: str) -> str:
    """The Wayland app_id Chrome gives an --app window for this site (default profile)."""
    u = urlparse(url)
    return f"chrome-{u.hostname}_{(u.path or '/').replace('/', '_')}-Default"


def build_command(app: str, url: str, which=shutil.which) -> list[str] | None:
    ok = LIVE_URL.fullmatch(url) if app == LIVE_HOME else url == LOCAL_URLS[app] if app in LOCAL_URLS else urlparse(url).scheme == "https"
    if app not in ALLOWED or not ok:
        return None
    if not browser_for(app, which):
        return None
    return [RUNNER] if app == "chrome" else [RUNNER, f"--app={url}"]


def toplevel(action: str, app_id: str) -> bool:
    """focus, minimize or close an open window (wlr-foreign-toplevel, supported by labwc)."""
    if not shutil.which("wlrctl"):
        return False
    return subprocess.run(["wlrctl", "toplevel", action, f"app_id:{app_id}"], capture_output=True).returncode == 0


def focus(app_id: str) -> bool:
    return toplevel("focus", app_id)


def handle(req: dict) -> str:
    app, url = str(req.get("app", "")), str(req.get("url", ""))
    if app == LIVE_HOME and req.get("hide") is True:
        return "hidden" if toplevel("minimize", app_id_for("http://127.0.0.1/live/")) else "not open"
    if req.get("fresh") is True:            # someone else signed in, or the window's sign-in ended: start over
        toplevel("close", app_id_for(url))
    elif focus("google-chrome" if app == "chrome" else app_id_for(url)):
        return "focused"
    cmd = build_command(app, url)
    if not cmd:
        return "refused"
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, start_new_session=True)
    return "launched"


DESKTOP_ENTRY = """[Desktop Entry]
Type=Application
Name=Google Chrome
Comment=The same Chrome, tabs and sign-ins as in CLOAK HOME
Exec=/usr/lib/cloak/cloak-chrome %U
Icon=google-chrome
Categories=Network;WebBrowser;
MimeType=text/html;x-scheme-handler/http;x-scheme-handler/https;
"""


def share_chrome(home: Path, which=shutil.which) -> None:
    """Desktop mode's app menu starts Chrome through CLOAK too, with the same profile."""
    if not any(which(b) for b in ("google-chrome-stable", "google-chrome")):
        return
    d = home / ".local/share/applications"
    for name, text in (("google-chrome.desktop", DESKTOP_ENTRY),
                       ("com.google.Chrome.desktop", "[Desktop Entry]\nType=Application\nName=Google Chrome\nNoDisplay=true\nExec=/usr/lib/cloak/cloak-chrome %U\n")):
        f = d / name
        if not f.is_file() or f.read_text() != text:
            d.mkdir(parents=True, exist_ok=True)
            f.write_text(text)


def run_cmd(cmd: list[str]) -> tuple[int, str]:
    if not shutil.which(cmd[0]):
        return 127, ""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return r.returncode, r.stdout


def main() -> None:
    sdir = Path(os.environ.get("CLOAK_SESSION_DIR", "/run/cloak/session"))
    queue = sdir / "launch"
    screens = DisplayAgent(sdir, run_cmd)   # resolution and size, see cloak/display.py
    clip = Clipboard(sdir)
    osk = OnScreenKeyboard(sdir, run_cmd)
    if browser_for("chrome"):               # so that it's ready by the time someone opens Chrome
        threading.Thread(target=Profile(profile_dir()).prepare, daemon=True).start()
    last = 0.0
    queue.mkdir(parents=True, exist_ok=True)
    # One agent for each display session: without this, every change of mode left one behind,
    # and they all answered the same request.
    while compositor_alive():
        for f in sorted(queue.glob("*.json")):
            try:
                req = json.loads(f.read_text())
                print(f"cloak-session-agent: {req.get('app')} {handle(req)}", file=sys.stderr)
            except (OSError, ValueError) as e:
                print(f"cloak-session-agent: bad request {f.name}: {e}", file=sys.stderr)
            finally:
                f.unlink(missing_ok=True)
        if time.monotonic() - last > 1.0:
            last = time.monotonic()
            try:
                screens.tick()
            except Exception as e:   # never let a screen problem stop app launching
                print(f"cloak-session-agent: display: {e}", file=sys.stderr)
            try:
                clip.tick()
                share_chrome(Path.home())
                osk.tick()
            except Exception as e:  # noqa: BLE001
                print(f"cloak-session-agent: {e}", file=sys.stderr)
        time.sleep(0.25)
    clip.stop()
    osk.stop()


if __name__ == "__main__":
    main()
