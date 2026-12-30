import QtQuick

// A skyline at night. Windows go on and off.
Item {
    id: w
    property bool moving: true
    Rectangle { anchors.fill: parent; gradient: Gradient { GradientStop { position: 0; color: "#070A18" } GradientStop { position: 0.62; color: "#2B2350" } GradientStop { position: 0.85; color: "#8A4A5E" } GradientStop { position: 1; color: "#C97A56" } } }
    Stars { anchors.fill: parent; moving: w.moving; low: 0.5; bright: 0.8 }
    function rnd(i) { return ((i * 7919 + 131) % 1009) / 1009 }
    Repeater { model: 3
        Canvas { readonly property int k: index; anchors.fill: parent; onWidthChanged: requestPaint(); onHeightChanged: requestPaint()
            onPaint: { var c = getContext("2d"), n = [26, 20, 14][k], bw = width / n; c.reset()
                for (var i = 0; i < n + 1; i++) { var h = height * ([0.3, 0.36, 0.3][k] + w.rnd(i * 3 + k * 50) * [0.2, 0.26, 0.16][k]), x = i * bw - bw * 0.3, bb = bw * (0.72 + w.rnd(i + 9) * 0.4)
                    c.fillStyle = ["#2C2748", "#191A33", "#0B0C1A"][k]; c.fillRect(x, height - h, bb, h)
                    if (w.rnd(i * 5 + k) > 0.72) c.fillRect(x + bb / 2 - 1.5, height - h - 34, 3, 36)
                    if (k > 0) for (var y = height - h + 12; y < height - 8; y += 15) for (var q = x + 7; q < x + bb - 8; q += 11) if (w.rnd(Math.round(q * 13 + y * 7)) > (k === 1 ? 0.7 : 0.78)) { c.fillStyle = w.rnd(Math.round(q + y)) > 0.25 ? "#CCFFCF87" : "#AA9CC8FF"; c.fillRect(q, y, 5, 7) } } } } }
    Repeater { model: 46
        Rectangle { x: w.width * w.rnd(index * 17); y: w.height * (0.62 + w.rnd(index * 29) * 0.36); width: 5; height: 7; color: "#FFDB9A"; property bool on: index % 2 === 0; opacity: on ? 0.95 : 0
            Behavior on opacity { NumberAnimation { duration: 500 } }
            Timer { interval: 3000 + w.rnd(index * 41) * 22000; running: w.moving; repeat: true; onTriggered: parent.on = !parent.on } } }
}
