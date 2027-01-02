"""Installing CLOAK from the USB stick onto a PC's disk."""
import json
import re
import shutil
import sqlite3
import struct
import subprocess
import uuid
from pathlib import Path

import pytest

from cloak import installer_core as ic

GB = 1000 ** 3


def lsblk_json(disks):
    return json.dumps({"blockdevices": disks})


class FakePC:
    """Plays a PC booted from the CLOAK USB stick: a 32 GB stick, a 512 GB NVMe SSD with
    Windows on it, an 8 GB SD card and a DVD drive."""

    def __init__(self, tmp: Path, live=True):
        self.tmp, self.live, self.calls, self.repart_ok = tmp, live, [], True
        self.disks = [
            {"name": "sda", "path": "/dev/sda", "type": "disk", "size": 32 * GB, "model": "SanDisk Ultra", "tran": "usb", "rm": True, "ro": False,
             "children": [{"path": "/dev/sda1", "partlabel": "cloak-live-boot", "fstype": "vfat"},
                          {"path": "/dev/sda2", "partlabel": "cloak-live-root" if live else "cloak-root-aaaaaa", "fstype": "ext4"}]},
            {"name": "nvme0n1", "path": "/dev/nvme0n1", "type": "disk", "size": 512 * GB, "model": "Samsung SSD 980 ", "tran": "nvme", "rm": False, "ro": False,
             "children": [{"path": "/dev/nvme0n1p1", "partlabel": "EFI system partition", "fstype": "vfat"},
                          {"path": "/dev/nvme0n1p2", "partlabel": "Microsoft reserved partition"},
                          {"path": "/dev/nvme0n1p3", "partlabel": "Basic data partition", "fstype": "ntfs"}]},
            {"name": "mmcblk0", "path": "/dev/mmcblk0", "type": "disk", "size": 8 * GB, "model": None, "tran": "mmc", "rm": True, "ro": False, "children": []},
            {"name": "sr0", "path": "/dev/sr0", "type": "rom", "size": GB, "model": "DVD", "tran": "sata", "rm": True, "ro": True},
        ]
        self.mounts = {}
        self.looks, self.slow = 0, 0                 # how often it was asked for the new partitions; asked this often before it has them

    def __call__(self, cmd):
        self.calls.append(cmd)
        if cmd[0] == "findmnt":
            return 0, "/dev/sda2\n"
        if cmd[:2] == ["lsblk", "--noheadings"] and "--inverse" in cmd:
            return 0, "/dev/sda2 part\n└─/dev/sda disk\n"
        if cmd[:2] == ["lsblk", "--noheadings"] and "PARTLABEL" in cmd:
            return 0, ("cloak-live-root" if self.live else "cloak-root-aaaaaa") + "\n"
        if cmd == ic.LSBLK:
            return 0, lsblk_json(self.disks)
        if cmd[0] == "systemd-repart":
            if not self.repart_ok:
                return 1, "Failed to wipe the disk"
            defs = Path(cmd[3].split("=", 1)[1])
            self.ident = (defs / "20-root.conf").read_text().split("cloak-root-")[1][:6]
            self.disks[1]["children"] = [{"path": "/dev/nvme0n1p1", "partlabel": f"cloak-boot-{self.ident}", "partuuid": "esp-uuid"},
                                         {"path": "/dev/nvme0n1p2", "partlabel": f"cloak-root-{self.ident}", "partuuid": "root-uuid"}]
            # "copy" the running system onto the new root
            new = self.tmp / "newroot"
            shutil.copytree(cmd[4].split("=", 1)[1], new, symlinks=True, ignore=shutil.ignore_patterns("efi", "cloak.db"))
            esp = self.tmp / "newesp"
            shutil.copytree(Path(cmd[4].split("=", 1)[1]) / "boot" / "efi", esp)
            return 0, ""
        if cmd[0] == "lsblk" and "--output" in cmd:
            # As the real lsblk: partitions are nested under their disk only when NAME is asked for. Without it the
            # list is flat, which once made every install on a real PC fail after the copy.
            self.looks += 1
            d = {k: v for k, v in self.disks[1].items() if k != "children" or self.looks > self.slow}
            kids = d.get("children", [])
            if "NAME" in cmd[cmd.index("--output") + 1].split(","):
                return 0, lsblk_json([d])
            return 0, lsblk_json([{k: v for k, v in d.items() if k != "children"}, *kids])
        if cmd[0] == "mount":
            dev, where = cmd[1], Path(cmd[2])
            src = self.tmp / ("newroot" if dev.endswith("p2") else "newesp")
            if where.exists() and not where.is_symlink():
                shutil.rmtree(where) if where.is_dir() else where.unlink()
            where.parent.mkdir(parents=True, exist_ok=True)
            where.symlink_to(src)
            return 0, ""
        return 0, ""


def live_system(tmp: Path) -> Path:
    src = tmp / "live"
    for d in ("etc/kernel", "boot/efi/loader/entries", "boot/efi/EFI/BOOT", "opt/cloak/releases/0.1.4/python/cloak", "var/lib/cloak", "etc/repart.d"):
        (src / d).mkdir(parents=True)
    (src / "etc/kernel/cmdline").write_text("root=PARTLABEL=cloak-live-root rw quiet splash\n")
    (src / "boot/efi/loader/entries/cloak.conf").write_text("title CLOAK OS\nlinux /vmlinuz\noptions root=PARTLABEL=cloak-live-root rw quiet splash\n")
    (src / "boot/efi/EFI/BOOT/BOOTX64.EFI").write_text("systemd-boot")
    (src / "etc/fstab").write_text("PARTLABEL=cloak-live-root / ext4 defaults,x-systemd.growfs 0 1\n")
    (src / "etc/machine-id").write_text("0123456789abcdef0123456789abcdef\n")
    (src / "etc/repart.d/50-root.conf").write_text("[Partition]\n")
    (src / "opt/cloak/releases/0.1.4/python/cloak/VERSION").write_text("0.1.4\n")
    (src / "opt/cloak/current").symlink_to("releases/0.1.4")
    return src


def make_db(data: Path):
    data.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(data / "cloak.db")
    db.execute("CREATE TABLE users (name)")
    db.execute("INSERT INTO users VALUES ('Alex')")
    db.commit()
    db.close()


def test_lists_disks_and_protects_the_stick(tmp_path):
    pc = FakePC(tmp_path)
    assert ic.is_live(pc) and ic.boot_disk(pc) == "/dev/sda"
    d = {x["path"]: x for x in ic.list_disks(pc)}
    assert set(d) == {"/dev/sda", "/dev/nvme0n1", "/dev/mmcblk0"}                  # no DVD drive
    assert d["/dev/sda"]["can_install"] is False and d["/dev/sda"]["why_not"] == "CLOAK is running from this one"
    ssd = d["/dev/nvme0n1"]
    assert ssd["can_install"] and ssd["has_windows"] and ssd["connection"] == "NVMe SSD" and ssd["model"] == "Samsung SSD 980" and ssd["size_text"] == "512 GB"
    assert d["/dev/mmcblk0"]["why_not"].startswith("Too small")
    assert not ic.is_live(FakePC(tmp_path, live=False))


def test_install_onto_the_ssd(tmp_path):
    pc = FakePC(tmp_path)
    data = tmp_path / "data"
    make_db(data)
    inst = ic.Installer(run=pc, state=data / "install", data=data, source=live_system(tmp_path))
    r = inst.install("/dev/nvme0n1", 512 * GB)
    assert r == {"ok": True}, r
    repart = next(c for c in pc.calls if c[0] == "systemd-repart")
    assert "--empty=force" in repart and repart[-1] == "/dev/nvme0n1"
    new = tmp_path / "newroot"
    assert (new / "etc/fstab").read_text() == "PARTUUID=root-uuid / ext4 defaults 0 1\nPARTUUID=esp-uuid /boot/efi vfat umask=0077 0 2\n"
    assert (new / "etc/kernel/cmdline").read_text() == "root=PARTUUID=root-uuid rw quiet splash\n"
    assert "options root=PARTUUID=root-uuid rw" in (tmp_path / "newesp/loader/entries/cloak.conf").read_text()
    machine = (new / "etc/machine-id").read_text()
    assert re.fullmatch(r"[0-9a-f]{32}\n", machine) and machine != "0123456789abcdef0123456789abcdef\n" and (new / "etc/cloak/installed").exists()
    assert not (new / "etc/repart.d").exists()
    assert (new / "opt/cloak/current").resolve().name == "0.1.4"                       # updates keep working
    db = sqlite3.connect(new / "var/lib/cloak/cloak.db")
    assert db.execute("SELECT name FROM users").fetchall() == [("Alex",)]              # the household comes along
    db.close()
    assert any(c[0] == "bootctl" and "install" in c for c in pc.calls)
    st = json.loads((data / "install/status.json").read_text())
    assert st["state"] == "done" and st["model"] == "Samsung SSD 980"
    defs = (tmp_path / "x")
    inst.definitions(defs, "abc123")
    root = (defs / "20-root.conf").read_text()
    assert "Label=cloak-root-abc123" in root and "ExcludeFiles=/proc/" in root and "ExcludeFiles=/var/lib/cloak/cloak.db" in root


@pytest.mark.parametrize("disk,size,msg", [
    ("/dev/sda", 32 * GB, "running from this one"), ("/dev/mmcblk0", 8 * GB, "Too small"),
    ("/dev/nvme0n1", 500 * GB, "doesn't match"), ("/dev/sdz", 1, "isn't connected"),
])
def test_refuses_the_wrong_disk(tmp_path, disk, size, msg):
    pc = FakePC(tmp_path)
    inst = ic.Installer(run=pc, state=tmp_path / "st", data=tmp_path, source=live_system(tmp_path))
    r = inst.install(disk, size)
    assert r["ok"] is False and msg in r["message"]
    assert not any(c[0] == "systemd-repart" for c in pc.calls)                         # nothing erased


def test_failed_copy_is_reported(tmp_path):
    pc = FakePC(tmp_path)
    pc.repart_ok = False
    inst = ic.Installer(run=pc, state=tmp_path / "st", data=tmp_path, source=live_system(tmp_path))
    r = inst.install("/dev/nvme0n1", 512 * GB)
    assert r["ok"] is False and "Failed to wipe" in r["message"]
    assert json.loads((tmp_path / "st/status.json").read_text())["state"] == "failed"


def test_waits_for_slow_partitions_and_says_what_it_saw(tmp_path):
    for slow, ok in ((4, True), (999, False)):
        home = tmp_path / str(slow)
        home.mkdir()
        pc = FakePC(home)
        pc.slow = slow
        make_db(home / "data")
        inst = ic.Installer(run=pc, state=home / "st", data=home / "data", source=live_system(home), sleep=lambda s: None)
        r = inst.install("/dev/nvme0n1", 512 * GB)
        assert r["ok"] is ok, r
        if not ok:
            assert "it sees: none" in r["message"] and "Restart the PC" in r["message"]


@pytest.mark.parametrize("nested", [True, False])
def test_reads_both_shapes_of_lsblk(nested):
    a, b = ({"path": f"/dev/x{i}", "partlabel": f"cloak-{n}-1", "partuuid": n} for i, n in enumerate(("boot", "root")))
    disk = {"path": "/dev/x", "partlabel": None, "partuuid": None}
    rows = [{**disk, "children": [a, b]}] if nested else [disk, a, b]
    inst = ic.Installer(run=lambda cmd: (0, lsblk_json(rows)))
    assert set(inst.find_partitions("/dev/x", ["cloak-root-1", "cloak-boot-1"])) == {"cloak-root-1", "cloak-boot-1"}


def gpt(img: Path):
    with open(img, "rb") as f:
        f.seek(512)
        h = f.read(92)
        lba, n, sz = struct.unpack("<Q", h[72:80])[0], *struct.unpack("<II", h[80:88])
        f.seek(lba * 512)
        out = []
        for _ in range(n):
            e = f.read(sz)
            if e[:16] != b"\0" * 16:
                first, last = struct.unpack("<QQ", e[32:48])
                out.append({"label": e[56:128].decode("utf-16le").rstrip("\0"), "uuid": str(uuid.UUID(bytes_le=e[16:32])), "first": first, "last": last})
        return out


@pytest.mark.skipif(not shutil.which("systemd-repart") or not shutil.which("debugfs") or not shutil.which("mkfs.ext4"), reason="needs systemd-repart and e2fsprogs")
def test_real_partitioning_onto_a_disk_image(tmp_path):
    """Runs the real systemd-repart with the installer's partition plan onto a 4 GB
    (sparse) disk image, copying a small stand-in system, then reads the result."""
    src = live_system(tmp_path)
    for d in ("proc/1", "tmp", "var/lib/cloak/install"):
        (src / d).mkdir(parents=True, exist_ok=True)
    (src / "proc/1/status").write_text("x")
    (src / "tmp/junk").write_text("x")
    (src / "var/lib/cloak/cloak.db").write_text("live db: copied separately")
    (src / "var/lib/cloak/photos.txt").write_text("kept")
    img = tmp_path / "pc-disk.img"
    with open(img, "wb") as f:
        f.truncate(4 * GB)
    inst = ic.Installer(with_esp=False)                       # no FAT tools in this test machine
    defs = tmp_path / "defs"
    inst.definitions(defs, "c0ffee")
    r = subprocess.run(["systemd-repart", "--empty=force", "--dry-run=no", f"--definitions={defs}", f"--copy-source={src}", "--no-pager", str(img)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-800:]
    parts = gpt(img)
    assert [p["label"] for p in parts] == ["cloak-root-c0ffee"]
    p = parts[0]
    assert (p["last"] - p["first"] + 1) * 512 > 3.9 * GB                                # fills the disk
    part = tmp_path / "root.part"
    with open(img, "rb") as f, open(part, "wb") as out:
        f.seek(p["first"] * 512)
        left = (p["last"] - p["first"] + 1) * 512
        out.truncate(left)
        while left:                                  # sparse copy: skip the empty space
            chunk = f.read(min(left, 1 << 20))
            if chunk.strip(b"\0"):
                out.seek(out.tell())
                out.write(chunk)
            else:
                out.seek(len(chunk), 1)
            left -= len(chunk)

    def ls(path):
        r = subprocess.run(["debugfs", "-R", f"ls -p {path}", str(part)], capture_output=True, text=True)
        return {line.split("/")[5] for line in r.stdout.splitlines() if line.count("/") >= 6} - {".", ".."}

    assert {"etc", "opt", "var", "boot", "proc", "tmp"} <= ls("/")
    assert ls("/proc") == set() and ls("/tmp") == set()                                 # copied as empty folders
    assert ls("/var/lib/cloak") == {"photos.txt", "install"} and ls("/var/lib/cloak/install") == set()   # no raw live database, no install status
    assert "BOOTX64.EFI" not in str(ls("/boot/efi"))
    assert ls("/opt/cloak") == {"releases", "current"}


def test_install_api(client, owner, tmp_path):
    from conftest import as_user
    inst = client.app.state.core.modules["install"]
    pc = FakePC(tmp_path)
    inst.run = pc
    s = client.get("/api/v1/system/install").json()
    assert s["live"] and [d["path"] for d in s["disks"] if d["can_install"]] == ["/dev/nvme0n1"]
    adult = as_user(client, "Jo", "adult")
    assert client.post("/api/v1/system/install", json={"disk": "/dev/nvme0n1", "size": 512 * GB}, headers=adult).status_code == 403
    assert client.post("/api/v1/system/install", json={"disk": "/dev/sda", "size": 32 * GB}).status_code == 422
    assert client.post("/api/v1/system/install", json={"disk": "/dev/nvme0n1", "size": 1}).status_code == 422
    assert client.post("/api/v1/system/install/restart").status_code == 409            # not installed yet
    r = client.post("/api/v1/system/install", json={"disk": "/dev/nvme0n1", "size": 512 * GB})
    assert r.status_code == 202 and r.json()["model"] == "Samsung SSD 980"
    assert json.loads((inst.state / "request.json").read_text()) == {"action": "install", "disk": "/dev/nvme0n1", "size": 512 * GB}
    assert client.post("/api/v1/system/install", json={"disk": "/dev/nvme0n1", "size": 512 * GB}).status_code == 409   # one at a time
    (inst.state / "request.json").unlink()
    (inst.state / "status.json").write_text(json.dumps({"state": "done"}))
    assert client.post("/api/v1/system/install/restart").status_code == 202
    assert json.loads((inst.state / "request.json").read_text()) == {"action": "restart"}
    inst.run = FakePC(tmp_path, live=False)                                             # already installed
    assert client.get("/api/v1/system/install").json() == {"live": False, "disks": [], "status": {"state": "done"}, "busy": True}
