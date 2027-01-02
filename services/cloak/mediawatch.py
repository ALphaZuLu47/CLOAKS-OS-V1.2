"""What only the screen's own session can see about media, passed on to cloakd.

cloakd is a system service with a private /tmp. Run by the session agent, this leaves in
/run/cloak/session (kept in memory, never on the disk):

* bus            where the session's message bus is, so cloakd can ask players what's on
* windows.json   which app windows are open and their titles: Chrome calls every site
                 "Chrome", and this is how CLOAK knows that it's Spotify
* art/           the cover of what's playing (Chrome puts it in a file in /tmp)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path
from urllib.parse import unquote, urlparse

ART_MAX = 4 << 20
PICTURES = (b"\x89PNG\r\n", b"\xff\xd8\xff", b"RIFF", b"GIF8")
BUS = re.compile(r"unix:(path|abstract)=[\w./-]{1,200}(,guid=[0-9a-f]{32})?")


def art_key(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:24]


def parse_windows(out: str) -> list[dict]:
    """`wlrctl toplevel list` prints "app-id: title" for each window."""
    rows = (line.partition(": ") for line in out.splitlines())
    return [{"app": a.strip(), "title": t.strip()[:300]} for a, sep, t in rows if sep]


def picture(url: str) -> bytes | None:
    """A cover a player left in /tmp: a plain file of this user's, and really a picture."""
    u = urlparse(url)
    path = unquote(u.path)
    if u.scheme != "file" or not path.startswith("/tmp/") or ".." in path:
        return None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_size > ART_MAX:
            return None
        data = f.read(ART_MAX)
    return data if data.startswith(PICTURES) else None


class MediaWatch:
    def __init__(self, session_dir: Path, run):
        self.dir, self.run, self.last, self.beat = session_dir, run, "", 0

    def write(self, name: str, text: str) -> None:
        tmp = self.dir / (name + ".tmp")
        tmp.write_text(text)
        tmp.replace(self.dir / name)

    def tick(self) -> None:
        self.beat += 1
        bus = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
        if self.beat == 1 and BUS.fullmatch(bus):
            self.write("bus", bus)
        if self.beat % 2 == 0:
            return
        rc, out = self.run(["wlrctl", "toplevel", "list"])
        if rc == 0:
            text = json.dumps(parse_windows(out))
            if text != self.last:
                self.write("windows.json", text)
                self.last = text
        rc, out = self.run(["playerctl", "-a", "metadata", "--format", "{{mpris:artUrl}}"])
        self.covers([u for u in out.splitlines() if u.startswith("file:///tmp/")] if rc == 0 else [])

    def covers(self, urls: list[str]) -> None:
        d = self.dir / "art"
        keep = {art_key(u): u for u in urls[:8]}
        for key, url in keep.items():
            if not (d / key).is_file() and (data := picture(url)):
                d.mkdir(exist_ok=True)
                (d / (key + ".tmp")).write_bytes(data)
                (d / (key + ".tmp")).replace(d / key)
        for f in d.glob("*") if d.is_dir() else []:
            if f.name not in keep:
                f.unlink(missing_ok=True)
