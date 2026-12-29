"""Starts Google Chrome (or Chromium) for CLOAK, in both modes. Run by cloak-chrome.

* One profile for CLOAK HOME and Desktop mode, so sign-ins, tabs and passwords are the same
  in both. From a USB stick or SD card it is kept in memory: see browser_profile.py.
* If Chrome crashes it is opened again with the same tabs. That includes the quiet way out:
  when Chrome loses its connection to the screen it closes as if someone had asked it to.
* After two crashes within an hour Chrome draws with the processor instead of the graphics
  chip, until Chrome or CLOAK is updated or a week has passed.
* How Chrome ended, and what it said just before a crash, goes to the system log (and to the
  start-up report on the USB stick).

"cloak-chrome --save" writes the profile in memory to the disk; the system runs it at shutdown.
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
from collections import deque
from pathlib import Path

from cloak.browser_profile import Profile, owner

NAMES = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser")
FLAGS = ["--ozone-platform=wayland", "--no-first-run", "--no-default-browser-check", "--start-maximized",
         "--hide-crash-restore-bubble", "--enable-features=TouchpadOverscrollHistoryNavigation"]
RELAUNCHES = 3               # in a row; a run of ten minutes starts the count again
SAVE_FIRST, SAVE_EVERY = 45, 180
CACHE_BYTES = 300 << 20
NOTABLE = re.compile(r"Fatal|GPU process|gpu_process|Wayland.*error|out of memory", re.I)


def log(text: str) -> None:
    print("cloak-chrome: " + text, file=sys.stderr, flush=True)


def profile_dir() -> Path:
    return Path(os.environ.get("CLOAK_BROWSER_PROFILE", Path.home() / ".config" / "cloak-browser"))


def compositor_alive() -> bool:
    """False while CLOAK switches modes: then every window closes, and that isn't a crash."""
    pid = os.environ.get("LABWC_PID", "")
    if not pid.isdigit():
        return True
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def asked_to_close(since: float) -> bool:
    """cloak-session-end leaves this note when it closes Chrome for a change of mode. An older
    note was for the Chrome before this one."""
    try:
        return (Path(os.environ["XDG_RUNTIME_DIR"]) / "cloak-closing").stat().st_mtime >= since
    except (KeyError, OSError):
        return False


def crashed(status: int) -> bool:
    return (status < 0 or status >= 128) and status not in (-15, -2, -1, 143, 130, 129)     # asked to stop isn't a crash


class Browser:
    def __init__(self, binary: str, profile: Path):
        self.binary, self.store = binary, Profile(profile)
        self.profile = profile
        self.mark = profile.with_name(profile.name + ".crashes")

    # -- graphics -------------------------------------------------------------
    def version(self) -> str:
        try:
            chrome = subprocess.run([self.binary, "--version"], capture_output=True, text=True, timeout=15).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            chrome = ""
        try:
            return chrome + " / " + (Path(__file__).parent / "VERSION").read_text().strip()
        except OSError:
            return chrome

    def crashes(self) -> list[float]:
        """When it crashed with these versions, in the last week."""
        try:
            d = json.loads(self.mark.read_text())
            if d["version"] == self.version():
                return [t for t in d["at"] if 0 <= time.time() - t < 7 * 86400]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return []

    def note_crash(self) -> None:
        self.mark.parent.mkdir(parents=True, exist_ok=True)
        self.mark.write_text(json.dumps({"version": self.version(), "at": [*self.crashes(), time.time()][-20:]}))

    def no_gpu(self) -> bool:
        at = self.crashes()
        return any(b - a < 3600 for a, b in zip(at, at[1:], strict=False))

    # -- running --------------------------------------------------------------
    def running(self) -> bool:
        return owner(self.profile) != 0

    def command(self, args: list[str], restore: bool = False) -> list[str]:
        cmd = [self.binary, f"--user-data-dir={self.profile}", f"--disk-cache-size={CACHE_BYTES}", *FLAGS]
        if self.no_gpu():
            cmd.append("--disable-gpu")
        return cmd + (["--restore-last-session"] if restore else []) + args

    def lost_screen(self, last: list[str]) -> bool:
        """Did it close because its connection to the screen broke? Its exit status is then 0."""
        if any("Fatal Wayland" in x for x in last):
            return True
        try:
            return json.loads((self.profile / "Default/Preferences").read_text())["profile"]["exit_type"] == "SessionEnded"
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def once(self, args: list[str], restore: bool) -> tuple[int, list[str]]:
        # Without DISPLAY: Chrome draws on Wayland, and its helpers would start an X server just to look around
        env = {k: v for k, v in os.environ.items() if k != "DISPLAY"}
        p = subprocess.Popen(self.command(args, restore), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.PIPE, text=True, errors="replace", env=env)
        last: deque[str] = deque(maxlen=25)

        def read() -> None:
            told = 0
            for x in p.stderr:
                x = x.rstrip()[:300]
                last.append(x)
                if told < 20 and NOTABLE.search(x):
                    told += 1
                    log(x)

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        wait = SAVE_FIRST
        while True:
            try:
                status = p.wait(wait)
                break
            except subprocess.TimeoutExpired:
                if wait == SAVE_FIRST:
                    log("graphics: " + graphics(p.pid))
                wait = SAVE_EVERY
                self.save()
        reader.join(2)                      # its last words; helpers that outlive it can keep the pipe open
        return status, list(last)

    def save(self) -> None:
        try:
            self.store.save()
        except OSError as e:
            log(f"couldn't save the profile: {e}")

    def run(self, args: list[str]) -> int:
        began = time.monotonic()
        self.profile = self.store.prepare()
        if self.running():                  # another window or tab in the Chrome that is already open
            return self.once(args, False)[0]
        log(f"opening, profile {'in memory' if self.store.in_memory() else 'on disk'}, ready in {time.monotonic() - began:.1f} s"
            f"{', without graphics acceleration' if self.no_gpu() else ''}")
        restore = not args                  # Chrome itself (no address): carry on with the tabs from last time
        left = RELAUNCHES
        while True:
            began, opened = time.monotonic(), time.time() - 0.05
            status, last = self.once(args, restore)
            ran = time.monotonic() - began
            why = f"crashed (status {status})" if crashed(status) else \
                "lost its connection to the screen and closed" if status == 0 and self.lost_screen(last) else ""
            if why:
                time.sleep(0.7)
            if not why or asked_to_close(opened) or not compositor_alive():
                log(f"closed after {ran:.0f} s")
                self.save()
                return status if not why else 0
            log(f"Chrome {why} after {ran:.0f} s. Its last messages:\n" + ("\n".join("  " + x for x in last) or "  (none)"))
            self.note_crash()
            left = RELAUNCHES if ran > 600 else left - 1
            if left < 0:
                self.save()
                return 1
            restore = not any(a.startswith("--app=") for a in args)
            if restore:
                args = []


def graphics(pid: int) -> str:
    """Does Chrome use the graphics chip? For the log."""
    try:
        kids = subprocess.run(["pgrep", "-f", "type=gpu-process"], capture_output=True, text=True, timeout=5).stdout.split()
        for k in kids:
            if any(os.readlink(f).startswith("/dev/dri/") for f in Path(f"/proc/{k}/fd").iterdir()):
                return "graphics chip"
        return "processor only" if kids else "no graphics process"
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def main(argv: list[str]) -> int:
    if argv == ["--save"]:
        print("saved" if Profile(profile_dir()).save() else "nothing to save")
        return 0
    binary = next((b for b in NAMES if shutil.which(b)), None)
    if not binary:
        log("no browser is installed")
        return 127
    return Browser(binary, profile_dir()).run(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
