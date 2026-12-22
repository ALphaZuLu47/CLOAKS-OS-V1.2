#!/bin/sh
# Run the CLOAK HOME shell in a 1280x800 window for development.
# Uses Qt's `qml` tool if present, otherwise PySide6 (pip install PySide6).
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
export QT_IM_MODULE=${QT_IM_MODULE:-qtvirtualkeyboard}
export QT_QUICK_CONTROLS_STYLE=Basic
for q in /usr/lib/qt6/bin/qml qml6; do
    if command -v "$q" >/dev/null 2>&1; then exec "$q" "$HERE/shell/Main.qml" -- --windowed; fi
done
exec python3 - "$HERE/shell/Main.qml" <<'PY'
import sys
from PySide6.QtCore import QCoreApplication, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
QCoreApplication.setApplicationName("cloak-shell")
app = QGuiApplication(sys.argv[:1] + ["--windowed"])
engine = QQmlApplicationEngine()
engine.load(QUrl.fromLocalFile(sys.argv[1]))
sys.exit(app.exec() if engine.rootObjects() else 1)
PY
