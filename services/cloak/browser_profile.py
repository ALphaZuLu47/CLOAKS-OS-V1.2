"""Keeps Chrome's profile in memory while CLOAK runs from a USB stick or an SD card.

Chrome flushes its databases to disk hundreds of times while pages load. On an internal
drive that takes no time; on a USB stick each flush can take a good part of a second and
Chrome freezes meanwhile. So there Chrome works on a copy in memory (/dev/shm), and CLOAK
saves that copy to the stick every few minutes, when Chrome closes and at shutdown.

A save never touches the copy that is already on the stick: it builds the next one beside it
(files that didn't change are shared by hard links), flushes it once, and swaps the two. So
pulling the plug at any moment leaves a complete profile, at most a few minutes old.
"""
from __future__ import annotations

import fcntl
import os
import shutil
import stat
from contextlib import contextmanager
from pathlib import Path

# Caches and the like: Chrome makes them again, so they stay in memory only
SKIP = {"Cache", "Code Cache", "GPUCache", "GrShaderCache", "ShaderCache", "GraphiteDawnCache", "DawnGraphiteCache",
        "DawnWebGPUCache", "DawnCache", "component_crx_cache", "extensions_crx_cache", "Crashpad", "BrowserMetrics",
        "Snapshots", "OptGuideOnDeviceModel", ".ready"}
SIDE = ("-journal", "-wal", "-shm")         # belong to the database of the same name
MAX_BYTES = 1 << 30
MIN_FREE = 3 << 30


def skipped(name: str) -> bool:
    return name in SKIP or name.startswith("Singleton") or name.startswith("BrowserMetrics")


def slow_disk(path: Path) -> bool:
    """Is this on a USB stick or an SD card?"""
    forced = os.environ.get("CLOAK_BROWSER_RAM", "")
    if forced:
        return forced == "1"
    while not path.exists() and path != path.parent:
        path = path.parent
    dev = path.stat().st_dev
    where = os.path.realpath(f"/sys/dev/block/{os.major(dev)}:{os.minor(dev)}")
    return "/usb" in where or "/mmcblk" in where


def free_memory() -> int:
    try:
        return next(int(x.split()[1]) * 1024 for x in Path("/proc/meminfo").read_text().splitlines() if x.startswith("MemAvailable"))
    except (OSError, StopIteration, ValueError):
        return 0


def _files(root: Path):
    for d, dirs, names in os.walk(root):
        dirs[:] = [x for x in dirs if not skipped(x) and not os.path.islink(os.path.join(d, x))]
        yield Path(d), [n for n in names if not skipped(n)]


def _stat(p: Path):
    try:
        s = p.lstat()
        return (s.st_size, s.st_mtime_ns) if stat.S_ISREG(s.st_mode) else None
    except OSError:
        return None


class Profile:
    def __init__(self, disk: Path, ram: Path | None = None):
        self.disk = disk
        self.ram = ram or Path(os.environ.get("CLOAK_BROWSER_SHM", "/dev/shm")) / f"cloak-browser-{os.getuid()}"
        self.next, self.prev = (disk.with_name(disk.name + x) for x in (".next", ".prev"))

    @contextmanager
    def lock(self, wait: bool = True):
        self.disk.parent.mkdir(parents=True, exist_ok=True)
        with open(self.disk.with_name(self.disk.name + ".lock"), "w") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
            except BlockingIOError:
                yield False
                return
            yield True

    def in_memory(self) -> bool:
        try:
            return self.ram.lstat().st_uid == os.getuid() and (self.ram / ".ready").is_file()
        except OSError:
            return False

    def current(self) -> Path:
        return self.ram if self.in_memory() else self.disk

    def _recover(self) -> None:
        """Power was lost in the middle of a swap."""
        if not self.disk.exists():
            for d in (self.next, self.prev):
                if d.is_dir():
                    d.rename(self.disk)
                    break
        for d in (self.next, self.prev):
            shutil.rmtree(d, ignore_errors=True)

    def prepare(self) -> Path:
        """Where Chrome should work. Loads the profile into memory the first time after start-up."""
        with self.lock():
            if self.in_memory():
                return self.ram
            self._recover()
            if not slow_disk(self.disk) or owner(self.disk):
                return self.disk
            size = sum((_stat(d / n) or (0, 0))[0] for d, names in _files(self.disk) for n in names) if self.disk.exists() else 0
            if size > MAX_BYTES or free_memory() < MIN_FREE + size:
                return self.disk
            tmp = self.ram.with_name(self.ram.name + ".loading")
            try:
                shutil.rmtree(tmp, ignore_errors=True)
                shutil.rmtree(self.ram, ignore_errors=True)
                tmp.mkdir(mode=0o700)
                if self.disk.exists():
                    for d, names in _files(self.disk):
                        to = tmp / d.relative_to(self.disk)
                        to.mkdir(exist_ok=True, mode=0o700)
                        for n in names:
                            if _stat(d / n):
                                shutil.copy2(d / n, to / n)
                (tmp / ".ready").touch()
                tmp.rename(self.ram)
            except OSError as e:
                shutil.rmtree(tmp, ignore_errors=True)
                print(f"cloak-chrome: couldn't load the profile into memory ({e}); using the disk", flush=True)
                return self.disk
            return self.ram

    def _copy(self, base: Path, new: Path, old: Path) -> None:
        """One file, or a database with its journal: again if Chrome wrote to it meanwhile."""
        group = [base, *(base.with_name(base.name + x) for x in SIDE)]
        for _ in range(5):
            before = [_stat(p) for p in group]
            for p, was in zip(group, before, strict=True):
                (new / p.name).unlink(missing_ok=True)
                if was is None:
                    continue
                try:
                    if _stat(old / p.name) == was:
                        os.link(old / p.name, new / p.name)
                    else:
                        shutil.copyfile(p, new / p.name)
                        os.chmod(new / p.name, 0o600)
                        os.utime(new / p.name, ns=(was[1], was[1]))
                except FileNotFoundError:
                    pass
            if [_stat(p) for p in group] == before:
                return

    def changed(self) -> bool:
        seen = set()
        for d, names in _files(self.ram):
            rel = d.relative_to(self.ram)
            for n in names:
                seen.add(rel / n)
                now = _stat(d / n)
                if now and now != _stat(self.disk / rel / n):
                    return True
        return any((d.relative_to(self.disk) / n) not in seen for d, names in _files(self.disk) for n in names)

    def save(self, wait: bool = True) -> bool:
        """Memory to disk. True if something was written."""
        if not self.in_memory():
            return False
        with self.lock(wait) as mine:
            if not mine or not self.changed():
                return False
            shutil.rmtree(self.next, ignore_errors=True)
            for d, names in _files(self.ram):
                rel = d.relative_to(self.ram)
                (self.next / rel).mkdir(parents=True, exist_ok=True, mode=0o700)
                here = set(names)
                for n in names:
                    if not any(n.endswith(x) and n[:-len(x)] in here for x in SIDE):
                        self._copy(d / n, self.next / rel, self.disk / rel)
            os.sync()
            shutil.rmtree(self.prev, ignore_errors=True)
            if self.disk.exists():
                self.disk.rename(self.prev)
            self.next.rename(self.disk)
            fd = os.open(self.disk.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            shutil.rmtree(self.prev, ignore_errors=True)
            return True


def owner(profile: Path) -> int:
    """The process that has this profile open, or 0. Chrome keeps a link SingletonLock -> host-pid."""
    try:
        pid = int(os.readlink(profile / "SingletonLock").rsplit("-", 1)[1])
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError, IndexError):
        return 0
