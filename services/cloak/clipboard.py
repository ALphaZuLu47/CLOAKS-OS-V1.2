"""Keeps what was copied when CLOAK switches between CLOAK HOME and Desktop mode.

On Wayland the clipboard belongs to the running display session, and the two modes are two
sessions: copying in one and pasting in the other lost it. The session agent keeps the last
copied text in /run (memory, never the disk; only the cloak user can read it) and hands it
to the next session. It also keeps text after the app it was copied from is closed.

Needs wl-clipboard, which cloak-store adds to devices that don't have it yet.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

MAX = 1024 * 1024


class Clipboard:
    def __init__(self, session_dir: Path, which=shutil.which):
        self.file, self.which = session_dir / "clipboard", which
        self.watch: subprocess.Popen | None = None
        self.restored = False

    def save(self, data: bytes) -> None:
        if not data or len(data) > MAX:
            return
        tmp = self.file.with_name(".clipboard.tmp")
        tmp.unlink(missing_ok=True)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, self.file)

    def tick(self) -> None:
        """Called every second or so: start once the tools are there, restart if it stopped."""
        if not (self.which("wl-copy") and self.which("wl-paste")):
            return
        if not self.restored:
            self.restored = True
            if self.file.is_file():
                with self.file.open("rb") as f:
                    subprocess.run(["wl-copy", "--type", "text/plain;charset=utf-8"], stdin=f, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=5)
        if self.watch is None or self.watch.poll() is not None:
            # Runs "clipboard.py save" with the text on its input each time something is copied
            self.watch = subprocess.Popen(["wl-paste", "--type", "text", "--no-newline", "--watch",
                                           sys.executable, "-m", "cloak.clipboard", str(self.file.parent)],
                                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop(self) -> None:
        if self.watch is not None and self.watch.poll() is None:
            self.watch.terminate()


if __name__ == "__main__":
    # Password managers mark what shouldn't be kept; wl-paste passes that on
    if os.environ.get("CLIPBOARD_STATE") not in ("sensitive", "clear", "nil"):
        Clipboard(Path(sys.argv[1])).save(sys.stdin.buffer.read(MAX + 1))
