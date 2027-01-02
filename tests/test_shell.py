"""Every screen must be readable by the Qt that CLOAK devices have (Debian 13's 6.8.2), not just by a newer one.

Once, a word that only 6.8 reserves (`long`) left the clock widget blank on devices after an update that passed
every other test."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SHELL = Path(__file__).resolve().parents[1] / "shell"
DEVICE_QT = "6.8.2"


def qmllint() -> str:
    PySide6 = pytest.importorskip("PySide6", reason="needs PySide6-Essentials (pip install -e 'services[test]')")
    if PySide6.__version__ != DEVICE_QT:
        pytest.skip(f"needs Qt {DEVICE_QT}, as on devices; this is {PySide6.__version__}")
    f = Path(PySide6.__file__).parent / ("qmllint.exe" if sys.platform == "win32" else "qmllint")
    return str(f) if f.exists() else shutil.which("qmllint") or pytest.fail("Qt came without qmllint")


def problems(tool: str, files: list[Path]) -> list[str]:
    r = subprocess.run([tool, "--bare", *map(str, files)], capture_output=True, text=True)
    out = (r.stdout + r.stderr).splitlines()
    return [x for x in out if "[syntax]" in x or "Failed to parse" in x or "Expected token" in x or "error while loading" in x]


def test_every_screen_is_readable_on_a_device(tmp_path):
    tool = qmllint()
    bad = tmp_path / "Bad.qml"
    bad.write_text("import QtQuick\nItem { property real long }\n")
    assert problems(tool, [bad])                                  # the check itself works
    files = sorted(SHELL.rglob("*.qml"))
    assert len(files) > 60
    assert problems(tool, files) == []
