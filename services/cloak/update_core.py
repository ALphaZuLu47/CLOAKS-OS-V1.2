"""CLOAK updates: signed update bundles, and the installer that applies them safely.

This file stands alone (standard library + `cryptography`), because the root-run
installer must keep working even if the CLOAK version it is replacing is broken. The
image copies it to /usr/lib/cloak/updater/, and every bundle carries a fresh copy.

A bundle (`cloak-<version>.cloakupdate`) is an uncompressed tar holding:
    manifest.json   version, notes, sha256 of the payload, Debian packages it needs
    manifest.sig    Ed25519 signature of manifest.json
    payload.tar.gz  python/cloak/…  shell/…  system/<allowed system files>

How an install goes (run as root by cloak-updater.service):
 1. verify the signature against /etc/cloak/update-keys/*.pub and the payload hash
 2. unpack to /opt/cloak/releases/<version>
 3. install any Debian packages it lists (from Debian's own signed archive)
 4. stop cloakd, back up the database, copy the allowed system files (backing up old ones)
 5. point /opt/cloak/current at the new release and restart cloakd and the screen
 6. wait for cloakd to report the new version and the screen to stay up
 7. if anything fails: put the old release, system files and database back, restart

Settings, users, photos and everything in /var/lib/cloak are never touched except for
the database backup and, on a failed update, its restore.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable

FORMAT = 1
BUNDLE_SUFFIX = ".cloakupdate"
KEEP_RELEASES = 3
HEALTH_SECONDS = 90
# The only system paths a bundle may write (relative to /). Keys are deliberately not here.
SYSTEM_ALLOW = ("etc/systemd/system/cloak", "usr/lib/cloak/", "usr/share/cloak/", "usr/share/plymouth/themes/cloak/",
                "usr/share/doc/cloak/", "etc/cloak/defaults/")
SYSTEM_DENY = ("usr/lib/cloak/updater/keys", "etc/cloak/update-keys")
_VERSION_RE = re.compile(r"^\d+(\.\d+){1,3}$")
_PKG_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]{1,62}$")


class UpdateError(Exception):
    pass


# ---------------------------------------------------------------------------
# Versions and keys
# ---------------------------------------------------------------------------
def parse_version(v: str) -> tuple[int, ...]:
    if not isinstance(v, str) or not _VERSION_RE.match(v):
        raise UpdateError(f"bad version {v!r}: use numbers like 0.2.0 or 0.1.57")
    return tuple(int(x) for x in v.split("."))


def newer(a: str, b: str) -> bool:
    """True if version a is newer than b."""
    pa, pb = parse_version(a), parse_version(b)
    n = max(len(pa), len(pb))
    return pa + (0,) * (n - len(pa)) > pb + (0,) * (n - len(pb))


def generate_key() -> tuple[bytes, str]:
    """A new signing key: (private key PEM, public key as base64 text for *.pub files)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    k = Ed25519PrivateKey.generate()
    pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    pub = k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return pem, base64.b64encode(pub).decode()


def load_private_key(pem: bytes):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    k = serialization.load_pem_private_key(pem, password=None)
    if not isinstance(k, Ed25519PrivateKey):
        raise UpdateError("the signing key must be an Ed25519 key (make one with: cloak-release keygen)")
    return k


def load_public_keys(keys_dir: Path) -> list:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    keys = []
    for p in sorted(Path(keys_dir).glob("*.pub")) if Path(keys_dir).is_dir() else []:
        try:
            keys.append(Ed25519PublicKey.from_public_bytes(base64.b64decode(p.read_text().strip())))
        except ValueError:
            continue
    return keys


# ---------------------------------------------------------------------------
# Building bundles (on your PC or in GitHub Actions)
# ---------------------------------------------------------------------------
def _add_tree(tar: tarfile.TarFile, src: Path, arc: str) -> None:
    for p in sorted(src.rglob("*")):
        if "__pycache__" in p.parts or p.suffix == ".pyc" or p.is_symlink():
            continue
        if p.is_file():
            info = tar.gettarinfo(str(p), arcname=f"{arc}/{p.relative_to(src).as_posix()}")
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            info.mtime = 0
            with p.open("rb") as f:
                tar.addfile(info, f)


def build_bundle(repo: Path, version: str, key_pem: bytes, out_dir: Path, notes: str = "",
                 apt: list[str] | None = None, min_version: str = "0.1.0") -> Path:
    """Package this repository's CLOAK code as a signed update."""
    parse_version(version)
    parse_version(min_version)
    for pkg in apt or []:
        if not _PKG_RE.match(pkg):
            raise UpdateError(f"bad package name {pkg!r}")
    repo = Path(repo)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=6) as tar:
        _add_tree(tar, repo / "services" / "cloak", "python/cloak")
        ver = tarfile.TarInfo("python/cloak/VERSION")
        data = (version + "\n").encode()
        ver.size, ver.mtime = len(data), 0
        tar.addfile(ver, io.BytesIO(data))
        for part in ("Main.qml", "design", "client", "ui", "icons", "fonts", "brand"):
            p = repo / "shell" / part
            if p.is_file():
                tar.add(str(p), arcname=f"shell/{part}")
            elif p.is_dir():
                _add_tree(tar, p, f"shell/{part}")
        overlay = repo / "os" / "overlay"
        for p in sorted(overlay.rglob("*")) if overlay.is_dir() else []:
            rel = p.relative_to(overlay).as_posix()
            if p.is_file() and not p.is_symlink() and system_path_allowed(rel):
                info = tar.gettarinfo(str(p), arcname=f"system/{rel}")
                info.uid = info.gid = 0
                info.mtime = 0
                with p.open("rb") as f:
                    tar.addfile(info, f)
        # the installer always travels with the update, so it can improve too
        core = repo / "services" / "cloak" / "update_core.py"
        tar.add(str(core), arcname="system/usr/lib/cloak/updater/update_core.py")
        tar.add(str(core.with_name("installer_core.py")), arcname="system/usr/lib/cloak/updater/installer_core.py")
    payload = buf.getvalue()
    manifest = {"format": FORMAT, "product": "cloak", "version": version, "min_version": min_version,
                "created": int(time.time()), "notes": notes.strip(), "apt": list(apt or []),
                "payload_sha256": hashlib.sha256(payload).hexdigest(), "payload_size": len(payload)}
    mbytes = json.dumps(manifest, indent=1, sort_keys=True).encode()
    sig = load_private_key(key_pem).sign(mbytes)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"cloak-{version}{BUNDLE_SUFFIX}"
    with tarfile.open(out, "w") as t:
        for name, data in (("manifest.json", mbytes), ("manifest.sig", sig), ("payload.tar.gz", payload)):
            info = tarfile.TarInfo(name)
            info.size, info.mtime = len(data), 0
            t.addfile(info, io.BytesIO(data))
    return out


def channel_entry(bundle: Path, url: str) -> dict:
    """The latest.json a device polls: what's newest and where to get it."""
    m = read_manifest(bundle)
    return {"version": m["version"], "notes": m["notes"], "created": m["created"], "url": url,
            "sha256": hashlib.sha256(Path(bundle).read_bytes()).hexdigest(), "size": Path(bundle).stat().st_size}


# ---------------------------------------------------------------------------
# Reading and verifying bundles
# ---------------------------------------------------------------------------
def _members(bundle: Path) -> dict[str, bytes]:
    try:
        with tarfile.open(bundle, "r:") as t:
            out = {}
            for m in t.getmembers():
                if m.name in ("manifest.json", "manifest.sig", "payload.tar.gz") and m.isfile():
                    out[m.name] = t.extractfile(m).read()
            return out
    except (tarfile.TarError, OSError) as e:
        raise UpdateError(f"not a CLOAK update file ({e})") from None


def read_manifest(bundle: Path) -> dict:
    """The manifest WITHOUT checking the signature (for display only)."""
    parts = _members(bundle)
    if "manifest.json" not in parts:
        raise UpdateError("not a CLOAK update file (no manifest)")
    return json.loads(parts["manifest.json"])


def verify_bundle(bundle: Path, keys_dir: Path) -> tuple[dict, bytes]:
    """Check signature and payload. Returns (manifest, payload bytes)."""
    parts = _members(bundle)
    if set(parts) != {"manifest.json", "manifest.sig", "payload.tar.gz"}:
        raise UpdateError("not a CLOAK update file (missing parts)")
    keys = load_public_keys(keys_dir)
    if not keys:
        raise UpdateError("this device has no update keys, so it can't check updates")
    from cryptography.exceptions import InvalidSignature
    for k in keys:
        try:
            k.verify(parts["manifest.sig"], parts["manifest.json"])
            break
        except InvalidSignature:
            continue
    else:
        raise UpdateError("the update isn't signed by a key this device trusts")
    m = json.loads(parts["manifest.json"])
    if m.get("format") != FORMAT or m.get("product") != "cloak":
        raise UpdateError("this update is for a different product or format")
    parse_version(m["version"])
    if hashlib.sha256(parts["payload.tar.gz"]).hexdigest() != m.get("payload_sha256"):
        raise UpdateError("the update file is damaged (payload doesn't match its signature)")
    for pkg in m.get("apt", []):
        if not _PKG_RE.match(pkg):
            raise UpdateError(f"bad package name {pkg!r}")
    return m, parts["payload.tar.gz"]


def system_path_allowed(rel: str) -> bool:
    rel = rel.lstrip("/")
    return any(rel.startswith(a) for a in SYSTEM_ALLOW) and not any(rel.startswith(d) for d in SYSTEM_DENY)


def safe_extract(payload: bytes, dest: Path) -> list[str]:
    """Unpack, refusing anything that could escape `dest` or isn't a plain file/folder."""
    written = []
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as t:
        for m in t.getmembers():
            p = PurePosixPath(m.name)
            if p.is_absolute() or ".." in p.parts or not p.parts:
                raise UpdateError(f"unsafe path in update: {m.name}")
            if not (m.isfile() or m.isdir()):
                raise UpdateError(f"links and devices aren't allowed in updates: {m.name}")
            top = p.parts[0]
            if top not in ("python", "shell", "system"):
                raise UpdateError(f"unexpected file in update: {m.name}")
            if top == "system" and m.isfile() and not system_path_allowed("/".join(p.parts[1:])):
                raise UpdateError(f"updates can't change {'/'.join(p.parts[1:])}")
            target = dest / Path(*p.parts)
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with t.extractfile(m) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
            os.chmod(target, 0o755 if m.mode & 0o111 else 0o644)
            written.append("/".join(p.parts))
    if not (dest / "python" / "cloak" / "__main__.py").exists():
        raise UpdateError("the update has no CLOAK program in it")
    return written


# ---------------------------------------------------------------------------
# The installer (runs as root)
# ---------------------------------------------------------------------------
@dataclass
class Paths:
    base: Path = Path("/opt/cloak")                  # releases/<version>, current -> releases/<version>
    state: Path = Path("/var/lib/cloak/updates")     # request.json, status.json, history.json, incoming/, backup/
    data: Path = Path("/var/lib/cloak")              # cloak.db lives here
    keys: Path = Path("/etc/cloak/update-keys")
    sysroot: Path = Path("/")                        # where system/ files go

    @property
    def releases(self) -> Path:
        return self.base / "releases"

    @property
    def current(self) -> Path:
        return self.base / "current"


def run_cmd(cmd: list[str]) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900,
                           env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"})
        return r.returncode, (r.stdout + r.stderr)[-2000:]
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def http_health(version: str) -> bool:
    try:
        with urllib.request.urlopen("http://127.0.0.1:8470/api/v1/health", timeout=3) as r:
            return json.load(r).get("version") == version
    except (OSError, ValueError):
        return False


@dataclass
class Installer:
    paths: Paths = field(default_factory=Paths)
    run: Callable[[list[str]], tuple[int, str]] = run_cmd
    healthy: Callable[[str], bool] = http_health
    sleep: Callable[[float], None] = time.sleep
    health_seconds: int = HEALTH_SECONDS

    # -- bookkeeping -----------------------------------------------------
    def current_version(self) -> str | None:
        try:
            return (self.paths.current / "python" / "cloak" / "VERSION").read_text().strip()
        except OSError:
            return None

    def installed(self) -> list[str]:
        if not self.paths.releases.is_dir():
            return []
        vs = [p.name for p in self.paths.releases.iterdir() if p.is_dir() and _VERSION_RE.match(p.name)]
        return sorted(vs, key=parse_version)

    def status(self, state: str, **kw) -> None:
        self.paths.state.mkdir(parents=True, exist_ok=True)
        body = {"state": state, "at": int(time.time()), **kw}
        tmp = self.paths.state / "status.json.tmp"
        tmp.write_text(json.dumps(body))
        os.replace(tmp, self.paths.state / "status.json")

    def log(self, entry: dict) -> None:
        f = self.paths.state / "history.json"
        try:
            hist = json.loads(f.read_text())
        except (OSError, ValueError):
            hist = []
        hist.insert(0, {"at": int(time.time()), **entry})
        f.write_text(json.dumps(hist[:30]))

    def _switch(self, version: str) -> None:
        tmp = self.paths.base / ".current.tmp"
        if tmp.is_symlink() or tmp.exists():
            tmp.unlink()
        os.symlink(f"releases/{version}", tmp)
        os.replace(tmp, self.paths.current)

    def _restart(self, reload: bool) -> None:
        if reload:
            self.run(["systemctl", "daemon-reload"])
        self.run(["systemctl", "restart", "cloakd.service"])
        self.run(["systemctl", "restart", "cloak-session.service"])

    def _wait_healthy(self, version: str) -> str | None:
        """None when healthy, otherwise what went wrong."""
        deadline = self.health_seconds
        waited = 0.0
        while waited < deadline:
            if self.healthy(version):
                # the screen must start and stay up too
                self.sleep(10)
                rc, _ = self.run(["systemctl", "is-active", "--quiet", "cloak-session.service"])
                return None if rc == 0 else "the screen didn't start"
            self.sleep(2)
            waited += 2
        return f"CLOAK didn't come back as {version} within {deadline} seconds"

    def _db(self) -> Path:
        return self.paths.data / "cloak.db"

    def _backup_db(self, dest: Path) -> bool:
        if not self._db().exists():
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        src = sqlite3.connect(self._db())
        try:
            out = sqlite3.connect(dest)
            with out:
                src.backup(out)
            out.close()
        finally:
            src.close()
        return True

    def _restore_db(self, backup: Path) -> None:
        if backup.exists():
            for ext in ("-wal", "-shm"):
                Path(str(self._db()) + ext).unlink(missing_ok=True)
            shutil.copy2(backup, self._db())
            shutil.chown(self._db(), "cloak", "cloak") if _has_user("cloak") else None

    def _apply_system(self, release: Path, backup: Path) -> tuple[list[str], list[str], bool]:
        """Copy system/ files into place. Returns (replaced, created, units_changed)."""
        replaced, created, units = [], [], False
        sysdir = release / "system"
        for src in sorted(sysdir.rglob("*")) if sysdir.is_dir() else []:
            if not src.is_file():
                continue
            rel = src.relative_to(sysdir).as_posix()
            dst = self.paths.sysroot / rel
            if dst.exists() and dst.read_bytes() == src.read_bytes():
                continue
            if dst.exists():
                (backup / "system" / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, backup / "system" / rel)
                replaced.append(rel)
            else:
                created.append(rel)
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".cloak-new")
            shutil.copy2(src, tmp)
            os.replace(tmp, dst)
            units = units or rel.startswith("etc/systemd/")
        return replaced, created, units

    def _undo_system(self, backup: Path, replaced: list[str], created: list[str]) -> None:
        for rel in replaced:
            shutil.copy2(backup / "system" / rel, self.paths.sysroot / rel)
        for rel in created:
            (self.paths.sysroot / rel).unlink(missing_ok=True)

    def _prune(self, keep: set[str]) -> None:
        vs = self.installed()
        for v in vs[:-KEEP_RELEASES]:
            if v not in keep:
                shutil.rmtree(self.paths.releases / v, ignore_errors=True)
                shutil.rmtree(self.paths.state / "backup" / v, ignore_errors=True)

    # -- actions -----------------------------------------------------------
    def install(self, bundle: Path, allow_downgrade: bool = False) -> dict:
        prev = self.current_version()
        try:
            self.status("verifying", file=bundle.name)
            m, payload = verify_bundle(bundle, self.paths.keys)
            v = m["version"]
            if prev and not allow_downgrade and not newer(v, prev):
                raise UpdateError(f"{v} isn't newer than the installed {prev}")
            if prev and newer(m.get("min_version", "0.0.0"), prev):
                raise UpdateError(f"{v} needs {m['min_version']} or later installed first")
        except UpdateError as e:
            self.status("failed", message=str(e), version=None, previous=prev)
            self.log({"result": "refused", "message": str(e), "file": bundle.name})
            return {"ok": False, "message": str(e)}

        self.status("installing", version=v, previous=prev)
        rel = self.paths.releases / v
        stage = self.paths.releases / f".{v}.unpack"
        shutil.rmtree(stage, ignore_errors=True)
        try:
            stage.mkdir(parents=True)
            safe_extract(payload, stage)
            shutil.rmtree(rel, ignore_errors=True)
            os.replace(stage, rel)
        except (UpdateError, OSError) as e:
            shutil.rmtree(stage, ignore_errors=True)
            self.status("failed", version=v, previous=prev, message=f"couldn't unpack: {e}")
            self.log({"result": "failed", "version": v, "from": prev, "message": str(e)})
            return {"ok": False, "message": str(e)}

        missing = [p for p in m.get("apt", []) if self.run(["dpkg-query", "-W", "-f=${Status}", p])[0] != 0]
        if missing:
            self.status("installing", version=v, previous=prev, message="Installing " + ", ".join(missing))
            rc, out = self.run(["apt-get", "install", "-y", "--no-install-recommends", *missing])
            if rc != 0:
                rc, out = self.run(["apt-get", "update"])
                rc, out = self.run(["apt-get", "install", "-y", "--no-install-recommends", *missing]) if rc == 0 else (rc, out)
            if rc != 0:
                msg = "couldn't install " + ", ".join(missing)
                self.status("failed", version=v, previous=prev, message=msg)
                self.log({"result": "failed", "version": v, "from": prev, "message": msg})
                return {"ok": False, "message": msg}

        backup = self.paths.state / "backup" / v
        shutil.rmtree(backup, ignore_errors=True)
        backup.mkdir(parents=True)
        self.status("restarting", version=v, previous=prev)
        self.run(["systemctl", "stop", "cloakd.service"])
        had_db = self._backup_db(backup / "cloak.db")
        replaced, created, units = self._apply_system(rel, backup)
        (backup / "undo.json").write_text(json.dumps({"previous": prev, "replaced": replaced, "created": created, "db": had_db}))
        self._switch(v)
        self._restart(units)
        self.status("checking", version=v, previous=prev)
        problem = self._wait_healthy(v)
        if problem is None:
            self.status("done", version=v, previous=prev, notes=m.get("notes", ""))
            self.log({"result": "installed", "version": v, "from": prev, "notes": m.get("notes", "")})
            self._prune({v, prev or ""})
            return {"ok": True, "version": v}

        # put everything back
        self.run(["systemctl", "stop", "cloakd.service"])
        self._undo_system(backup, replaced, created)
        if prev:
            self._switch(prev)
        if had_db:
            self._restore_db(backup / "cloak.db")
        self._restart(units)
        self.status("rolled_back", version=prev, attempted=v, message=problem)
        self.log({"result": "rolled_back", "version": v, "from": prev, "message": problem})
        return {"ok": False, "message": problem, "rolled_back": True}

    def rollback(self) -> dict:
        """Go back to the release before this one (Settings › Updates, or recovery)."""
        cur = self.current_version()
        older = [v for v in self.installed() if cur is None or newer(cur, v)]
        if not older:
            self.status("failed", message="there's no earlier version on this device", version=cur)
            return {"ok": False, "message": "there's no earlier version on this device"}
        target = older[-1]
        self.status("restarting", version=target, previous=cur)
        self.run(["systemctl", "stop", "cloakd.service"])
        undo_dir = self.paths.state / "backup" / (cur or "")
        undo = {}
        try:
            undo = json.loads((undo_dir / "undo.json").read_text())
        except (OSError, ValueError):
            pass
        if undo.get("previous") == target:
            self._undo_system(undo_dir, undo.get("replaced", []), undo.get("created", []))
            if undo.get("db"):
                self._restore_db(undo_dir / "cloak.db")
        self._switch(target)
        self._restart(bool(undo.get("replaced") or undo.get("created")))
        problem = self._wait_healthy(target)
        self.status("done" if problem is None else "failed", version=target, previous=cur, rolled_back=True,
                    message=problem or f"Back on {target}")
        self.log({"result": "rolled_back_by_hand", "version": target, "from": cur, "message": problem or ""})
        return {"ok": problem is None, "version": target}

    def handle_request(self) -> dict:
        """Read request.json (written by cloakd), do it, and remove it."""
        req_file = self.paths.state / "request.json"
        try:
            req = json.loads(req_file.read_text())
        except (OSError, ValueError):
            return {"ok": False, "message": "no request"}
        req_file.unlink(missing_ok=True)
        if req.get("action") == "rollback":
            return self.rollback()
        if req.get("action") == "install":
            # only a file name, and only from our own incoming folder: never a path cloakd chose
            name = Path(str(req.get("file", ""))).name
            if not name.endswith(BUNDLE_SUFFIX):
                return {"ok": False, "message": "bad request"}
            return self.install(self.paths.state / "incoming" / name)
        return {"ok": False, "message": "unknown request"}


def _has_user(name: str) -> bool:
    try:
        import pwd
        pwd.getpwnam(name)
        return True
    except (KeyError, ImportError):
        return False


def main(argv: list[str]) -> int:
    """cloak-updater [request|install FILE|rollback|status]"""
    import fcntl   # Linux only, and only the installer needs it: the release tool runs on Windows and Macs too
    inst = Installer()
    cmd = argv[1] if len(argv) > 1 else "request"
    inst.paths.state.mkdir(parents=True, exist_ok=True)
    with open(inst.paths.state / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if cmd == "request":
            r = inst.handle_request()
        elif cmd == "install" and len(argv) > 2:
            r = inst.install(Path(argv[2]), allow_downgrade="--allow-downgrade" in argv)
        elif cmd == "rollback":
            r = inst.rollback()
        elif cmd == "status":
            r = {"current": inst.current_version(), "installed": inst.installed()}
        else:
            print(main.__doc__)
            return 2
    print(json.dumps(r))
    return 0 if r.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
