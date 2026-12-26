"""cloak-session-agent: runs inside the display session and opens app windows.

cloakd is a system service with no access to the screen, so when someone taps
Spotify (or asks the assistant to open it), cloakd drops a request into
/run/cloak/session/launch/. This agent, started by the session, picks it up and:

* brings the app's window forward if it is already open (music keeps playing), or
* starts Google Chrome (or Chromium for sites that don't need DRM) in app mode with
  CLOAK's own browser profile.

It also sets the screen's resolution and size (cloak/display.py).

It accepts only the apps cloakd knows about and only https:// URLs (plus Home Assistant on this device), so a stray file
in the queue can't launch arbitrary programs.

Status: written for Milestone 1, NOT YET RUN in a real Wayland session.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from cloak.display import DisplayAgent

# Home Assistant is the one app served by this device itself, so it's the one http:// address allowed
LOCAL_URLS = {"home-assistant": "http://127.0.0.1:8123/"}
ALLOWED = {"spotify", "apple-music", "youtube", "chrome", *LOCAL_URLS}
DRM_APPS = {"spotify", "apple-music"}


def browser_for(app: str, which=shutil.which) -> str | None:
    chrome = next((b for b in ("google-chrome-stable", "google-chrome") if which(b)), None)
    if chrome:
        return chrome
    if app in DRM_APPS:
        return None
    return next((b for b in ("chromium", "chromium-browser") if which(b)), None)


def app_id_for(url: str) -> str:
    """The Wayland app_id Chrome gives an --app window for this site (default profile)."""
    return f"chrome-{urlparse(url).hostname}__-Default"


def build_command(app: str, url: str, profile: Path, which=shutil.which) -> list[str] | None:
    if app not in ALLOWED or (url != LOCAL_URLS[app] if app in LOCAL_URLS else urlparse(url).scheme != "https"):
        return None
    browser = browser_for(app, which)
    if not browser:
        return None
    base = [browser, f"--user-data-dir={profile}", "--ozone-platform=wayland", "--no-first-run",
            "--no-default-browser-check", "--start-maximized", "--enable-features=TouchpadOverscrollHistoryNavigation"]
    return base + ([url] if app == "chrome" else [f"--app={url}"])


def focus(app_id: str) -> bool:
    """Bring an open window forward (wlr-foreign-toplevel, supported by labwc)."""
    if not shutil.which("wlrctl"):
        return False
    return subprocess.run(["wlrctl", "toplevel", "focus", f"app_id:{app_id}"], capture_output=True).returncode == 0


def handle(req: dict, profile: Path) -> str:
    app, url = str(req.get("app", "")), str(req.get("url", ""))
    if app != "chrome" and focus(app_id_for(url)):
        return "focused"
    cmd = build_command(app, url, profile)
    if not cmd:
        return "refused"
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    return "launched"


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
    last = 0.0
    profile = Path(os.environ.get("CLOAK_BROWSER_PROFILE", Path.home() / ".config" / "cloak-browser"))
    queue.mkdir(parents=True, exist_ok=True)
    while True:
        for f in sorted(queue.glob("*.json")):
            try:
                req = json.loads(f.read_text())
                print(f"cloak-session-agent: {req.get('app')} {handle(req, profile)}", file=sys.stderr)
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
        time.sleep(0.25)


if __name__ == "__main__":
    main()
