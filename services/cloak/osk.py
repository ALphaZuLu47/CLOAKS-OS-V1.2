"""The on-screen keyboard for apps: Chrome, Spotify and the other web apps, and Desktop mode.

CLOAK's own screens have their own keyboard (shell/Main.qml). Everything else uses
squeekboard, which comes up by itself when an app says a text field is selected and goes away
when it isn't any more. It does that only while GNOME's "screen keyboard" switch is on, so
this turns the switch on or off by Settings > Keyboard, mouse, touch:

  auto     with a touch screen, or when no keyboard is connected
  always, never

Run by the session agent, in both modes.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from cloak import inputdev

SVG_LOADERS = "/usr/lib/*/gdk-pixbuf-2.0/2.10.0/loaders/libpixbufloader*svg.so"
CSS = """/* CLOAK: the on-screen keyboard (squeekboard). Written by cloak/osk.py */
sq_view { background-color: #0B0B0C; }
sq_view sq_button { background: #232327; color: #EDEDEF; border-radius: 8px; }
sq_view sq_button:active { background: #4A4A50; }
sq_view sq_button.altline, sq_view sq_button.special, sq_view sq_button.wide,
sq_view sq_button.change-view, sq_view sq_button.change-view-2 { background: #17171A; }
sq_view sq_button.latched, sq_view sq_button.locked { background: #C9CACE; color: #16181C; }
sq_view #Return { background: #C9CACE; color: #16181C; }
"""


def svg_icons() -> bool:
    """Without this the shift, backspace and enter keys show the word "icon"."""
    return any(Path("/").glob(SVG_LOADERS[1:]))


def wanted(setting: str, devices: dict) -> bool:
    if setting in ("always", "never"):
        return setting == "always"
    return bool(devices.get("touchscreen")) or not devices.get("keyboard")


class OnScreenKeyboard:
    def __init__(self, session_dir: Path, run, home: Path | None = None, popen=subprocess.Popen, which=shutil.which):
        self.dir, self.run, self.popen, self.which = session_dir, run, popen, which
        self.home = home or Path.home()
        self.process, self.started, self.icons = None, -99.0, False
        self.on: bool | None = None

    def setting(self) -> str:
        try:
            return (self.dir / "osk").read_text().strip() or "auto"
        except OSError:
            return "auto"

    def style(self) -> None:
        f = self.home / ".config/gtk-3.0/gtk.css"
        if not f.exists() or (f.read_text() != CSS and "cloak/osk.py" in f.read_text()):     # never someone's own file
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(CSS)

    def tick(self) -> None:
        if not self.which("squeekboard"):
            return
        icons = svg_icons()
        if self.process and self.process.poll() is None and icons and not self.icons:
            self.stop()                                      # the icons have just been installed
        if (not self.process or self.process.poll() is not None) and time.monotonic() - self.started > 5:
            self.style()
            self.run(["gsettings", "set", "sm.puri.Squeekboard", "scale-in-horizontal-screen-orientation", "0.8"])
            self.started, self.icons = time.monotonic(), icons
            self.process = self.popen(["squeekboard"], env={**os.environ, "GTK_THEME": "Adwaita:dark"},
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        on = wanted(self.setting(), inputdev.detect())
        if on != self.on:
            rc, _ = self.run(["gsettings", "set", "org.gnome.desktop.a11y.applications", "screen-keyboard-enabled", "true" if on else "false"])
            if rc == 0:
                self.on = on
                print(f"cloak-session-agent: on-screen keyboard for apps {'on' if on else 'off'}", file=sys.stderr)

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(3)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.process, self.started = None, -99.0
