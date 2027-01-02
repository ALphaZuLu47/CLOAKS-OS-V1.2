"""Install CLOAK from the USB stick onto a PC's own disk.

The PC image is a live USB stick: CLOAK runs from it so you can try it first. In
Settings › Install on this PC (and on the welcome screen), you pick the PC's disk;
cloakd checks it and writes a request; cloak-installer.service (root) does the work:

 1. checks the disk again: a whole disk, not the stick CLOAK is running from, big enough,
    and the exact size you confirmed (so a swapped disk is never erased)
 2. ERASES it and makes two partitions with systemd-repart: a 1 GB boot partition
    (systemd-boot and the kernel) and the rest for CLOAK, copied from the running stick
 3. copies CLOAK's database safely (SQLite backup), so the household, PINs, Wi-Fi and
    settings you set up on the stick come along
 4. points the new copy at its own partitions (unique ids, so the stick and the
    installed CLOAK never mix), gives it a new machine id, and adds "CLOAK OS" to the
    PC's boot menu
 5. reports progress to /var/lib/cloak/install/status.json; then you restart
    and take out the stick once the screen goes dark (CLOAK still runs from it until then)

Status: tested here against disk image files (see tests/test_installer.py).
Run from the real USB stick image onto an empty 250 GB NVMe drive in a virtual PC (2027-01-01);
the PC then started from the drive without the stick. NOT YET CONFIRMED on a real PC.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

MIN_BYTES = 16 * 1000 ** 3            # 16 GB
LIVE_LABEL = "cloak-live-root"
ESP_BYTES = "1G"
# Never copied from the stick: kernel file systems, scratch space, mount points, caches,
# and the live database (copied separately with SQLite's backup, see step 3)
EXCLUDE = ["/boot/efi/", "/proc/", "/sys/", "/dev/", "/run/", "/tmp/", "/var/tmp/", "/mnt/", "/media/",
           "/var/cache/apt/archives/", "/var/log/journal/", "/var/lib/cloak/cloak.db", "/var/lib/cloak/cloak.db-wal",
           "/var/lib/cloak/cloak.db-shm", "/var/lib/cloak/install/", "/var/lib/cloak/updates/incoming/", "/swapfile",
           "/lost+found/"]


class InstallError(Exception):
    pass


def run_cmd(cmd: list[str]) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
        return r.returncode, (r.stdout + r.stderr)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def human(n: int) -> str:
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("bytes", "KB") else f"{n:.1f} {unit}".replace(".0 ", " ")
        n /= 1000
    return str(n)


# ---------------------------------------------------------------------------
# Finding disks
# ---------------------------------------------------------------------------
LSBLK = ["lsblk", "--json", "--bytes", "--output", "NAME,PATH,TYPE,SIZE,MODEL,TRAN,RM,RO,PARTLABEL,FSTYPE,LABEL,MOUNTPOINTS"]


def boot_disk(run=run_cmd) -> str | None:
    """The whole disk that / is on (the USB stick when live)."""
    rc, out = run(["findmnt", "--noheadings", "--output", "SOURCE", "--target", "/"])
    if rc != 0:
        return None
    src = out.strip().split("[")[0]
    rc, out = run(["lsblk", "--noheadings", "--paths", "--inverse", "--output", "PATH,TYPE", src])
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == "disk":
            return parts[0].lstrip("└─├│ ")
    return None


def root_label(run=run_cmd) -> str | None:
    rc, out = run(["findmnt", "--noheadings", "--output", "SOURCE", "--target", "/"])
    if rc != 0:
        return None
    rc, out = run(["lsblk", "--noheadings", "--nodeps", "--output", "PARTLABEL", out.strip().split("[")[0]])
    return out.strip() or None


def is_live(run=run_cmd) -> bool:
    return root_label(run) == LIVE_LABEL


def list_disks(run=run_cmd) -> list[dict]:
    """Disks CLOAK could be installed on, with what's on them now."""
    rc, out = run(LSBLK)
    if rc != 0:
        return []
    boot = boot_disk(run)
    disks = []
    for d in json.loads(out).get("blockdevices", []):
        if d.get("type") != "disk" or str(d.get("path", "")).startswith(("/dev/loop", "/dev/zram", "/dev/sr", "/dev/ram")):
            continue
        parts = d.get("children") or []
        fs = {p.get("fstype") for p in parts if p.get("fstype")}
        labels = {(p.get("partlabel") or "") + " " + (p.get("label") or "") for p in parts}
        has_windows = "ntfs" in fs or any("Microsoft" in l or "Basic data" in l for l in labels)
        has_cloak = any("cloak" in l for l in labels)
        size = int(d.get("size") or 0)
        why = None
        if d.get("path") == boot:
            why = "CLOAK is running from this one"
        elif str(d.get("ro")) in ("1", "True", "true"):
            why = "It's read-only"
        elif size < MIN_BYTES:
            why = f"Too small: CLOAK needs at least {human(MIN_BYTES)}"
        disks.append({"path": d["path"], "model": (d.get("model") or "").strip() or "Disk", "size": size, "size_text": human(size),
                      "connection": {"nvme": "NVMe SSD", "sata": "SATA", "usb": "USB", "mmc": "Memory card"}.get(d.get("tran") or "", d.get("tran") or "Internal"),
                      "removable": str(d.get("rm")) in ("1", "True", "true"), "partitions": len(parts),
                      "has_windows": has_windows, "has_cloak": has_cloak, "has_data": bool(parts),
                      "can_install": why is None, "why_not": why})
    return disks


# ---------------------------------------------------------------------------
# Installing
# ---------------------------------------------------------------------------
@dataclass
class Installer:
    run: Callable[[list[str]], tuple[int, str]] = run_cmd
    state: Path = Path("/var/lib/cloak/install")
    data: Path = Path("/var/lib/cloak")
    source: Path = Path("/")                     # the running system, copied to the new disk
    with_esp: bool = True                        # tests on machines without FAT tools turn this off
    register_boot: bool = True
    patience: int = 30                           # seconds to wait for the new partitions
    sleep: Callable[[float], None] = time.sleep

    def status(self, state: str, **kw) -> None:
        self.state.mkdir(parents=True, exist_ok=True)
        tmp = self.state / "status.json.tmp"
        tmp.write_text(json.dumps({"state": state, "at": int(time.time()), **kw}))
        os.replace(tmp, self.state / "status.json")

    def definitions(self, d: Path, ident: str) -> None:
        d.mkdir(parents=True, exist_ok=True)
        if self.with_esp:
            (d / "10-esp.conf").write_text(
                f"[Partition]\nType=esp\nLabel=cloak-boot-{ident}\nFormat=vfat\nSizeMinBytes={ESP_BYTES}\nSizeMaxBytes={ESP_BYTES}\n"
                "CopyFiles=/boot/efi:/\n")
        (d / "20-root.conf").write_text(
            f"[Partition]\nType=root\nLabel=cloak-root-{ident}\nFormat=ext4\nCopyFiles=/:/\n"
            + "".join(f"ExcludeFiles={x}\n" for x in EXCLUDE))

    def _partitions(self, disk: str) -> dict[str, dict]:
        """The disk's partitions by name. lsblk only nests them under the disk when NAME is among the
        columns; without it they come in one flat list. Read both, so this can't go wrong again."""
        self.run(["udevadm", "settle"])
        rc, out = self.run(["lsblk", "--json", "--output", "NAME,PATH,PARTLABEL,PARTUUID", disk])
        try:
            rows = json.loads(out).get("blockdevices", []) if rc == 0 else []
        except ValueError:
            rows = []
        found = {}
        while rows:
            d = rows.pop()
            rows += d.get("children") or []
            if d.get("partlabel") and d.get("partuuid") and d.get("path"):
                found[d["partlabel"]] = d
        return found

    def find_partitions(self, disk: str, want: list[str]) -> dict[str, dict]:
        """Linux needs a moment to notice new partitions, on some PCs a few seconds: wait, and ask it to look again."""
        for turn in range(self.patience):
            found = self._partitions(disk)
            if all(w in found for w in want):
                return found
            if turn % 5 == 1:
                self.run(["partx", "--update", disk])
                self.run(["udevadm", "trigger", "--settle", "--subsystem-match=block"])
            self.sleep(1)
        seen = ", ".join(sorted(self._partitions(disk))) or "none"
        raise InstallError(f"Linux doesn't show the new partitions (it sees: {seen}). Restart the PC from the USB stick and try again")

    def mount(self, dev: str, where: Path) -> None:
        where.mkdir(parents=True, exist_ok=True)
        rc, out = self.run(["mount", dev, str(where)])
        if rc != 0:
            raise InstallError(f"couldn't open the new {dev}: {out.strip()}")

    def unmount(self, where: Path) -> None:
        self.run(["umount", "--recursive", str(where)])

    def personalise(self, mnt: Path, root_uuid: str, esp_uuid: str | None) -> None:
        """Make the copy its own: its partitions, a new machine id, installed (not live)."""
        fstab = f"PARTUUID={root_uuid} / ext4 defaults 0 1\n"
        if esp_uuid:
            fstab += f"PARTUUID={esp_uuid} /boot/efi vfat umask=0077 0 2\n"
        (mnt / "etc" / "fstab").write_text(fstab)
        cmd = mnt / "etc" / "kernel" / "cmdline"
        if cmd.exists():
            cmd.write_text(re.sub(r"root=\S+", f"root=PARTUUID={root_uuid}", cmd.read_text()))
        entries = mnt / "boot" / "efi" / "loader" / "entries"
        for e in entries.glob("*.conf") if entries.is_dir() else []:
            e.write_text(re.sub(r"root=\S+", f"root=PARTUUID={root_uuid}", e.read_text()))
        shutil.rmtree(mnt / "etc" / "repart.d", ignore_errors=True)     # it already fills the disk
        # A new one of its own. (Not "uninitialized": that makes the first start ask set-up questions on
        # a text screen and switch every service on.)
        (mnt / "etc" / "machine-id").write_text(secrets.token_hex(16) + "\n")
        (mnt / "var" / "lib" / "dbus").mkdir(parents=True, exist_ok=True)
        (mnt / "var" / "lib" / "dbus" / "machine-id").unlink(missing_ok=True)
        (mnt / "etc" / "cloak").mkdir(parents=True, exist_ok=True)
        (mnt / "etc" / "cloak" / "installed").write_text(time.strftime("%Y-%m-%d %H:%M:%S\n"))

    def copy_database(self, mnt: Path) -> bool:
        src = self.data / "cloak.db"
        if not src.exists():
            return False
        dest = mnt / "var" / "lib" / "cloak" / "cloak.db"   # where cloakd keeps it on the installed system
        dest.parent.mkdir(parents=True, exist_ok=True)
        a, b = sqlite3.connect(src), sqlite3.connect(dest)
        try:
            with b:
                a.backup(b)
        finally:
            a.close()
            b.close()
        st = src.stat()
        os.chown(dest, st.st_uid, st.st_gid)
        os.chmod(dest, 0o600)
        return True

    def install(self, disk: str, confirm_size: int) -> dict:
        try:
            target = next((d for d in list_disks(self.run) if d["path"] == disk), None)
            if not target:
                raise InstallError("that disk isn't connected")
            if not target["can_install"]:
                raise InstallError(target["why_not"])
            if target["size"] != confirm_size:
                raise InstallError("the disk doesn't match the one you confirmed; nothing was changed")
            ident, note = secrets.token_hex(3), {}
            self.status("erasing", disk=disk, model=target["model"], step=1, steps=4)
            with tempfile.TemporaryDirectory(prefix="cloak-install-") as tmp:
                defs, mnt = Path(tmp) / "repart.d", Path(tmp) / "new"
                self.definitions(defs, ident)
                self.status("copying", disk=disk, model=target["model"], step=2, steps=4)
                rc, out = self.run(["systemd-repart", "--empty=force", "--dry-run=no", f"--definitions={defs}",
                                    f"--copy-source={self.source}", "--no-pager", disk])
                if rc != 0:
                    raise InstallError("copying CLOAK to the disk failed: " + out.strip()[-300:])
                names = [f"cloak-root-{ident}"] + ([f"cloak-boot-{ident}"] if self.with_esp else [])
                parts = self.find_partitions(disk, names)
                root, esp = parts[names[0]], parts.get(f"cloak-boot-{ident}")
                self.status("finishing", disk=disk, model=target["model"], step=3, steps=4)
                self.mount(root["path"], mnt)
                try:
                    if esp:
                        self.mount(esp["path"], mnt / "boot" / "efi")
                    self.copy_database(mnt)
                    self.personalise(mnt, root["partuuid"], esp["partuuid"] if esp else None)
                    if esp and self.register_boot:
                        self.status("boot", disk=disk, model=target["model"], step=4, steps=4)
                        rc, out = self.run(["bootctl", f"--esp-path={mnt / 'boot' / 'efi'}", "--efi-boot-option-description=CLOAK OS", "--no-pager", "install"])
                        if rc != 0:   # the fallback BOOTX64.EFI is already there, so the PC can still boot
                            note = {"note": "couldn't add CLOAK to the PC's boot menu; if it doesn't start by itself, choose the disk in the PC's boot menu",
                                    "detail": out.strip()[-300:]}
                    self.run(["sync"])
                finally:
                    self.unmount(mnt)
            self.status("done", disk=disk, model=target["model"], message="Installed. Restart, and take out the USB stick when the screen goes dark.", **note)
            return {"ok": True}
        except (InstallError, OSError, ValueError) as e:
            self.status("failed", disk=disk, message=str(e))
            return {"ok": False, "message": str(e)}

    def handle_request(self) -> dict:
        f = self.state / "request.json"
        try:
            req = json.loads(f.read_text())
        except (OSError, ValueError):
            return {"ok": False, "message": "no request"}
        f.unlink(missing_ok=True)
        if req.get("action") == "install":
            return self.install(str(req.get("disk", "")), int(req.get("size", -1)))
        if req.get("action") == "restart":
            self.run(["systemctl", "reboot"])
            return {"ok": True}
        return {"ok": False, "message": "unknown request"}


def main(argv: list[str]) -> int:
    """cloak-installer [request|disks]"""
    inst = Installer()
    cmd = argv[1] if len(argv) > 1 else "request"
    if cmd == "disks":
        print(json.dumps(list_disks(), indent=1))
        return 0
    if cmd == "request":
        r = inst.handle_request()
        print(json.dumps(r))
        return 0 if r.get("ok") else 1
    print(main.__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
