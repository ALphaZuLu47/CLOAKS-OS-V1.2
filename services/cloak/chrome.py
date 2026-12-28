"""Starts Google Chrome (or Chromium) for CLOAK, in both modes. Run by cloak-chrome.

* One profile for CLOAK HOME and Desktop mode, so sign-ins, tabs and passwords are the same
  in both.
* If Chrome crashes it is opened again with the same tabs. The usual reason on a PC is its
  graphics driver, so from then on Chrome draws with the processor instead, until Chrome is
  updated (then graphics acceleration gets another chance).
* What Chrome said just before a crash goes to the system log (and to the start-up report
  on the USB stick), so crashes can be looked into.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

NAMES = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser")
FLAGS = ["--ozone-platform=wayland", "--no-first-run", "--no-default-browser-check", "--start-maximized",
         "--hide-crash-restore-bubble", "--enable-features=TouchpadOverscrollHistoryNavigation"]
RELAUNCHES = 2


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


def crashed(status: int) -> bool:
    return (status < 0 or status >= 128) and status not in (-15, -2, -1, 143, 130, 129)     # asked to stop isn't a crash


class Browser:
    def __init__(self, binary: str, profile: Path):
        self.binary, self.profile = binary, profile
        self.mark = profile.with_name(profile.name + ".no-gpu")     # holds the version it happened with

    def version(self) -> str:
        try:
            return subprocess.run([self.binary, "--version"], capture_output=True, text=True, timeout=15).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return ""

    def no_gpu(self) -> bool:
        try:
            with_version = self.mark.read_text().strip()
        except OSError:
            return False
        if with_version == self.version():
            return True
        self.mark.unlink(missing_ok=True)
        return False

    def running(self) -> bool:
        """Chrome keeps a link called SingletonLock -> host-pid while this profile is open."""
        try:
            os.kill(int(os.readlink(self.profile / "SingletonLock").rsplit("-", 1)[1]), 0)
            return True
        except (OSError, ValueError, IndexError):
            return False

    def command(self, args: list[str], restore: bool = False) -> list[str]:
        cmd = [self.binary, f"--user-data-dir={self.profile}", *FLAGS]
        if self.no_gpu():
            cmd.append("--disable-gpu")
        return cmd + (["--restore-last-session"] if restore else []) + args

    def once(self, args: list[str], restore: bool) -> tuple[int, list[str]]:
        p = subprocess.Popen(self.command(args, restore), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.PIPE, text=True, errors="replace")
        last: deque[str] = deque(maxlen=25)
        t = threading.Thread(target=lambda: last.extend(x.rstrip()[:300] for x in p.stderr), daemon=True)
        t.start()
        status = p.wait()
        t.join(1)
        return status, list(last)

    def run(self, args: list[str]) -> int:
        # Opening Chrome itself (no address): carry on with the tabs from last time
        restore = not args and not self.running()
        for attempt in range(RELAUNCHES + 1):
            began = time.monotonic()
            status, last = self.once(args, restore)
            if not crashed(status):
                return status
            time.sleep(0.7)
            if not compositor_alive():
                return 0
            print(f"cloak-chrome: Chrome crashed (status {status}) after {time.monotonic() - began:.0f} s"
                  f"{'' if self.no_gpu() else ', with graphics acceleration'}. Its last messages:", file=sys.stderr)
            print("\n".join("  " + x for x in last) or "  (none)", file=sys.stderr, flush=True)
            if not self.no_gpu():
                self.mark.parent.mkdir(parents=True, exist_ok=True)
                self.mark.write_text(self.version() + "\n")
            restore = not any(a.startswith("--app=") for a in args)
            if restore:
                args = []
        return 1


def main(argv: list[str]) -> int:
    binary = next((b for b in NAMES if shutil.which(b)), None)
    if not binary:
        print("cloak-chrome: no browser is installed", file=sys.stderr)
        return 127
    return Browser(binary, profile_dir()).run(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
