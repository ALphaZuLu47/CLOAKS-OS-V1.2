"""Chrome's profile in memory: loading, saving, and surviving a pulled plug."""
import os
import sqlite3
import threading

import pytest

from cloak.browser_profile import Profile


@pytest.fixture
def prof(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOAK_BROWSER_RAM", "1")
    monkeypatch.setattr("cloak.browser_profile.free_memory", lambda: 8 << 30)
    disk = tmp_path / "home/cloak-browser"
    (disk / "Default/Cache").mkdir(parents=True)
    (disk / "Default/Cookies").write_text("c1")
    (disk / "Default/Same").write_text("same")
    (disk / "Default/Cache/x").write_text("junk")
    (disk / "SingletonLock").symlink_to("host-999999999")
    (tmp_path / "shm").mkdir()
    return Profile(disk, tmp_path / "shm/p")


def test_load_change_save(prof):
    assert prof.prepare() == prof.ram and prof.current() == prof.ram and oct(prof.ram.stat().st_mode)[-3:] == "700"
    assert (prof.ram / "Default/Cookies").read_text() == "c1"
    assert not (prof.ram / "Default/Cache").exists() and not os.path.lexists(prof.ram / "SingletonLock")
    assert prof.save() is False                                       # nothing changed: the stick isn't touched
    same = (prof.disk / "Default/Same").stat().st_ino
    (prof.ram / "Default/Cookies").write_text("c2 longer")
    (prof.ram / "Default/New").write_text("n")
    assert prof.save() is True
    assert (prof.disk / "Default/Cookies").read_text() == "c2 longer" and (prof.disk / "Default/New").exists()
    assert (prof.disk / "Default/Same").stat().st_ino == same         # not written again
    (prof.ram / "Default/New").unlink()
    assert prof.save() and not (prof.disk / "Default/New").exists()
    assert not prof.next.exists() and not prof.prev.exists()
    assert prof.prepare() == prof.ram                                 # the next Chrome carries on in memory


@pytest.mark.parametrize("moment", ["building", "between the two renames"])
def test_power_lost_during_a_save(prof, moment):
    if moment == "building":
        prof.next.mkdir()
        (prof.next / "half").write_text("x")
    else:
        prof.disk.rename(prof.prev)
        prof.next.mkdir()
        (prof.next / "complete").write_text("x")
    prof.prepare()
    assert (prof.disk / ("Default/Cookies" if moment == "building" else "complete")).exists()
    assert not prof.next.exists() and not prof.prev.exists()


def test_a_database_in_use_is_saved_whole(prof):
    """Save again and again while something writes to the database, as Chrome does."""
    prof.prepare()
    db = prof.ram / "Default/History"
    c = sqlite3.connect(db, check_same_thread=False)
    c.execute("create table t(a, b)")
    c.commit()
    stop = threading.Event()

    def write():
        i = 0
        while not stop.is_set():
            i += 1
            c.execute("insert into t values(?, ?)", (i, "x" * 500))
            c.execute("insert into t values(?, ?)", (-i, "x" * 500))
            c.commit()
            stop.wait(0.002)
    t = threading.Thread(target=write)
    t.start()
    try:
        for _ in range(15):
            prof.save()
            check = sqlite3.connect(prof.disk / "Default/History")
            assert check.execute("pragma integrity_check").fetchone()[0] == "ok"
            assert check.execute("select sum(a) from t").fetchone()[0] in (0, None)
            check.close()
            for x in ("-journal", "-wal", "-shm"):
                (prof.disk / f"Default/History{x}").unlink(missing_ok=True)
    finally:
        stop.set()
        t.join()


def test_stays_on_disk_when_that_is_better(prof, monkeypatch):
    monkeypatch.setattr("cloak.browser_profile.free_memory", lambda: 1 << 30)
    assert prof.prepare() == prof.disk and prof.save() is False       # little memory
    monkeypatch.setattr("cloak.browser_profile.free_memory", lambda: 8 << 30)
    monkeypatch.setenv("CLOAK_BROWSER_RAM", "0")
    assert prof.prepare() == prof.disk                                # an internal drive
