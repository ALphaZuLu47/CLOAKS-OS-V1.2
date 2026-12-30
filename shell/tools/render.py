#!/usr/bin/env python3
"""Render the CLOAK shell offscreen and save screenshots of chosen screens.

Development tool: needs PySide6 and a running cloakd. Usage:
    python3 shell/tools/render.py OUT_DIR [screen ...]
Screens: home launcher calendar tasks notes timers weather settings assistant sleep
"""
import sys
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_IM_MODULE", "qtvirtualkeyboard")
from PySide6.QtCore import QTimer, QUrl, QMetaObject, Q_ARG, QCoreApplication  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtQuick import QQuickWindow  # noqa: E402,F401

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
screens = sys.argv[2:] or ["home"]
QCoreApplication.setApplicationName("cloak-shell")
app = QGuiApplication(sys.argv[:1] + ["--windowed"] + [a for a in os.environ.get("RENDER_ARGS", "").split() if a])
engine = QQmlApplicationEngine()
errors = []
engine.warnings.connect(lambda ws: errors.extend(w.toString() for w in ws))
engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "Main.qml")))
if not engine.rootObjects():
    print("\n".join(errors)); sys.exit(1)
win = engine.rootObjects()[0]
shell = win.findChild(object, "shell")
queue = list(screens)

def step():
    if not queue:
        print("\n".join(sorted(set(errors))) or "no QML warnings"); app.quit(); return
    name = queue.pop(0)
    target = {"home": "", "assistant": "cloak.assistant", "smarthome": "cloak.home"}.get(name, name if name == "launcher" else "cloak." + name)
    if name == "sleep":
        QMetaObject.invokeMethod(win.findChild(object, "sleep"), "sleep")
    else:
        QMetaObject.invokeMethod(win.findChild(object, "sleep"), "wake")
        QMetaObject.invokeMethod(shell, "open", Q_ARG("QVariant", target)) if target else shell.setProperty("current", "")
    def shot():
        try:
            win.grabWindow().save(str(out / f"{name}.png")); print("saved", name, flush=True)
        except Exception as e:  # never hang the harness
            print("capture failed:", e); app.quit(); return
        if name == "assistant":
            QMetaObject.invokeMethod(win.findChild(object, "assistant") or shell, "close")
        QTimer.singleShot(200, step)
    QTimer.singleShot(int(os.environ.get("RENDER_WAIT_MS", "2500")), shot)

QTimer.singleShot(int(os.environ.get("RENDER_BOOT_MS", "3000")), step)
sys.exit(app.exec())
