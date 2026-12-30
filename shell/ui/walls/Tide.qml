import QtQuick

// A slow night sea under the moon
Item {
    id: w
    property bool moving: true
    Rectangle { anchors.fill: parent; gradient: Gradient { GradientStop { position: 0; color: "#070B1D" } GradientStop { position: 0.55; color: "#1C2C52" } GradientStop { position: 1; color: "#0A1428" } } }
    Stars { anchors.fill: parent; moving: w.moving; low: 0.5 }
    Glow { size: w.height * 0.9; x: w.width * 0.68 - size / 2; y: w.height * 0.27 - size / 2; tint: "#BFD2FF"; strength: 0.5 }
    Rectangle { width: w.height * 0.13; height: width; radius: width / 2; color: "#F2F4FB"; x: w.width * 0.68 - width / 2; y: w.height * 0.27 - width / 2 }
    Repeater { model: 5
        Canvas {
            id: c
            readonly property int k: index
            width: w.width * 2; height: w.height * 0.5; y: w.height * (0.5 + k * 0.095)
            onWidthChanged: requestPaint(); onHeightChanged: requestPaint()
            onPaint: { var g = getContext("2d"), n = 3 + k, a = 5 + k * 4, col = ["#29406E", "#213560", "#192A50", "#121F3E", "#0B142A"][k]; g.reset(); g.fillStyle = col; g.beginPath(); g.moveTo(0, height)
                for (var x = 0; x <= width; x += 6) { var u = x / (width / 2) * Math.PI * 2; g.lineTo(x, 26 + Math.sin(u * n) * a + Math.sin(u * (n + 3) + k) * a * 0.4) } g.lineTo(width, height); g.closePath(); g.fill()
                g.strokeStyle = Qt.rgba(0.75, 0.84, 1, 0.16 - k * 0.02); g.lineWidth = 1.5; g.beginPath(); for (x = 0; x <= width; x += 6) { u = x / (width / 2) * Math.PI * 2; var y = 26 + Math.sin(u * n) * a + Math.sin(u * (n + 3) + k) * a * 0.4; x ? g.lineTo(x, y) : g.moveTo(x, y) } g.stroke() }
            x: -w.width * 0.13 * k
            NumberAnimation on x { from: index % 2 ? -w.width : 0; to: index % 2 ? 0 : -w.width; duration: 90000 - index * 11000; loops: Animation.Infinite; running: w.moving && w.width > 0 }
        } }
}
