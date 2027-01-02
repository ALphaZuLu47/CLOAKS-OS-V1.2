"""Hardware abstraction layer.

Each function talks to the real system tool or kernel interface and reports
``available: False`` with a reason when the hardware or tool is not present.
Nothing here ever pretends: there is no simulated fallback. If simulators are
added later for development, they go in a top-level ``sim/`` directory that is never
installed in an image, and the shell labels anything they produce.

Board-specific details (backlight path, audio sink names) are detected at
runtime, so the same code runs on Raspberry Pi 5 and x86-64.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class HalResult:
    available: bool
    ok: bool = False
    value: object = None
    reason: str = ""
    extra: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        d = {"available": self.available, "ok": self.ok, "value": self.value}
        if self.reason:
            d["reason"] = self.reason
        d.update(self.extra)
        return d


def session_env() -> dict:
    """The environment of the screen's session. cloakd runs as the same Linux user but outside
    that session, so without this it finds neither PipeWire (sound) nor any media player."""
    from ..mediawatch import BUS
    env = dict(os.environ)
    run = env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    if "DBUS_SESSION_BUS_ADDRESS" not in env:
        bus = f"unix:path={run}/bus"
        try:      # where the session itself says its bus is
            said = (Path(env.get("CLOAK_SESSION_DIR", "/run/cloak/session")) / "bus").read_text().strip()
            bus = said if BUS.fullmatch(said) else bus
        except OSError:
            pass
        env["DBUS_SESSION_BUS_ADDRESS"] = bus
    return env


def _run(args: list[str], timeout: float = 15, input: str | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, input=input, env=session_env())
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", f"{args[0]} timed out")


def _missing(tool: str) -> HalResult:
    return HalResult(False, reason=f"{tool} is not installed on this system")


# ---- display -------------------------------------------------------------
BACKLIGHT_ROOT = Path("/sys/class/backlight")


def _backlight() -> Path | None:
    if not BACKLIGHT_ROOT.is_dir():
        return None
    devices = sorted(BACKLIGHT_ROOT.iterdir())
    return devices[0] if devices else None


def set_brightness(percent: int) -> HalResult:
    dev = _backlight()
    if dev is None:
        return HalResult(False, reason="This display has no software-controlled backlight")
    try:
        maximum = int((dev / "max_brightness").read_text())
        (dev / "brightness").write_text(str(max(1, round(maximum * percent / 100))))
        return HalResult(True, ok=True, value=percent)
    except OSError as e:
        return HalResult(True, ok=False, reason=f"Could not set brightness: {e.strerror}")


# ---- audio (PipeWire via wpctl) -----------------------------------------
def set_volume(percent: int) -> HalResult:
    if not shutil.which("wpctl"):
        return _missing("wpctl (PipeWire)")
    r = _run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{percent / 100:.2f}"])
    return HalResult(True, ok=r.returncode == 0, value=percent, reason=r.stderr.strip())


def get_volume() -> HalResult:
    if not shutil.which("wpctl"):
        return _missing("wpctl (PipeWire)")
    r = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    if r.returncode != 0:
        return HalResult(True, ok=False, reason=r.stderr.strip())
    # "Volume: 0.40" or "Volume: 0.40 [MUTED]"
    parts = r.stdout.split()
    try:
        return HalResult(True, ok=True, value=round(float(parts[1]) * 100), extra={"muted": "[MUTED]" in r.stdout})
    except (IndexError, ValueError):
        return HalResult(True, ok=False, reason=f"Unexpected wpctl output: {r.stdout.strip()}")


# ---- time zone (systemd-timedated) --------------------------------------
def set_timezone(tz: str) -> HalResult:
    if not shutil.which("timedatectl"):
        return _missing("timedatectl")
    r = _run(["timedatectl", "set-timezone", tz])
    return HalResult(True, ok=r.returncode == 0, value=tz, reason=r.stderr.strip())


def list_timezones() -> list[str]:
    zi = Path("/usr/share/zoneinfo/tzdata.zi")
    if shutil.which("timedatectl"):
        r = _run(["timedatectl", "list-timezones", "--no-pager"])
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.split()
    if zi.exists():  # fallback: parse zone names from tzdata
        return sorted(line.split()[1] for line in zi.read_text().splitlines() if line.startswith("Z "))
    return []


# ---- network (NetworkManager via nmcli) ---------------------------------
def _nm_fields(line: str) -> list[str]:
    # nmcli -t escapes ':' inside values as '\:'
    out, cur, esc = [], "", False
    for ch in line:
        if esc:
            cur += ch
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return out


def network_status() -> HalResult:
    if not shutil.which("nmcli"):
        return _missing("nmcli (NetworkManager)")
    r = _run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"])
    if r.returncode != 0:
        return HalResult(True, ok=False, reason=r.stderr.strip())
    devices = []
    for line in r.stdout.splitlines():
        dev, typ, state, conn = (_nm_fields(line) + ["", "", "", ""])[:4]
        if typ in ("wifi", "ethernet"):
            devices.append({"device": dev, "type": typ, "state": state, "connection": conn})
    online = any(d["state"] == "connected" for d in devices)
    return HalResult(True, ok=True, value={"online": online, "devices": devices})


def wifi_scan() -> HalResult:
    if not shutil.which("nmcli"):
        return _missing("nmcli (NetworkManager)")
    r = _run(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list", "--rescan", "auto"], timeout=30)
    if r.returncode != 0:
        return HalResult(True, ok=False, reason=r.stderr.strip())
    seen: dict[str, dict] = {}
    for line in r.stdout.splitlines():
        inuse, ssid, signal, security = (_nm_fields(line) + ["", "", "", ""])[:4]
        if not ssid:
            continue
        entry = {"ssid": ssid, "signal": int(signal or 0), "secure": bool(security.strip()), "connected": inuse == "*"}
        if ssid not in seen or entry["signal"] > seen[ssid]["signal"]:
            seen[ssid] = entry
    return HalResult(True, ok=True, value=sorted(seen.values(), key=lambda n: -n["signal"]))


def wifi_connect(ssid: str, password: str | None) -> HalResult:
    if not shutil.which("nmcli"):
        return _missing("nmcli (NetworkManager)")
    # The password goes to NetworkManager through a 0600 "passwd-file" (documented for
    # `nmcli connection up`), so it never appears in the process list.
    # NOT YET TESTED ON HARDWARE: see DEVELOPMENT_STATUS.md.
    import tempfile

    name = f"cloak-{ssid}"[:64]
    _run(["nmcli", "connection", "delete", "id", name])  # replace any earlier profile
    add = ["nmcli", "connection", "add", "type", "wifi", "con-name", name, "ifname", "*", "ssid", ssid]
    if password:
        add += ["wifi-sec.key-mgmt", "wpa-psk"]
    r = _run(add)
    if r.returncode != 0:
        return HalResult(True, ok=False, value=ssid, reason=(r.stderr or r.stdout).strip())
    up = ["nmcli", "--wait", "30", "connection", "up", "id", name]
    if password:
        fd, path = tempfile.mkstemp(prefix="cloak-wifi-", dir=os.environ.get("XDG_RUNTIME_DIR") or None)
        try:
            with os.fdopen(fd, "w") as f:
                f.write(f"802-11-wireless-security.psk:{password}\n")
            r = _run(up + ["passwd-file", path], timeout=45)
        finally:
            os.unlink(path)
        # Open question for hardware testing: whether NetworkManager keeps a secret
        # supplied this way for the next boot. If not, Milestone 2 switches to the
        # NetworkManager D-Bus API, which can store it without a command line.
    else:
        r = _run(up, timeout=45)
    return HalResult(True, ok=r.returncode == 0, value=ssid, reason=(r.stderr or r.stdout).strip() if r.returncode else "")
