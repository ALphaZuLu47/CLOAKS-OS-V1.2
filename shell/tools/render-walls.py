#!/usr/bin/env python3
"""Draw the small previews of CLOAK's own live wallpapers (services/cloak/data/walls/live-*.jpg).
Development tool: needs PySide6, Pillow and a running cloakd the shell is signed in to."""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QCoreApplication, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQuick import QQuickView  # noqa: E402

root = Path(__file__).resolve().parents[2]
out = root / "services/cloak/data/walls"
ids = [w["id"] for w in json.loads((root / "services/cloak/data/themes.json").read_text())["wallpapers"] if w.get("live")]
QCoreApplication.setApplicationName("cloak-shell")
app = QGuiApplication(sys.argv[:1])
page = Path("/tmp/cloak-wall.qml")
page.write_text(f'''import QtQuick
import "file://{root}/shell/ui"
import "file://{root}/shell/design"
import "file://{root}/shell/client"
Item {{ width: 1280; height: 800; property string wall: "none"
    Component.onCompleted: Api.loadMe(function() {{}})
    Connections {{ target: Api; function onLooksChanged() {{ Theme.apply(Api.looks, Api.settings) }} }}
    Wallpaper {{ anchors.fill: parent; wall: parent.wall; blank: "black"; dim: 0; running: false }} }}''')
view = QQuickView()
view.setSource(QUrl.fromLocalFile(str(page)))
view.show()


def step() -> None:
    if not ids:
        app.quit()
        return
    wid = ids.pop(0)
    view.rootObject().setProperty("wall", wid)

    def shot() -> None:
        import io

        from PIL import Image
        from PySide6.QtCore import QBuffer
        b = QBuffer()
        b.open(QBuffer.OpenModeFlag.WriteOnly)
        view.grabWindow().save(b, "PNG")
        Image.open(io.BytesIO(bytes(b.data()))).convert("RGB").resize((384, 240), Image.LANCZOS).save(out / f"{wid}.jpg", quality=70, optimize=True)
        QTimer.singleShot(50, step)
    QTimer.singleShot(900, shot)


QTimer.singleShot(2500, step)
sys.exit(app.exec())
