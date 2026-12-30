import QtQuick

// Three ridges along the bottom, each darker than the one behind
Canvas {
    id: h
    property color far: "#26324d"
    property color near: "#0b1020"
    property int seed: 3
    property real tall: 0.34
    onFarChanged: requestPaint(); onNearChanged: requestPaint(); onWidthChanged: requestPaint()
    onPaint: {
        var c = getContext("2d"); c.reset()
        for (var k = 0; k < 3; k++) {
            var t = k / 2, y0 = height * (1 - h.tall * (1 - t * 0.62)), amp = height * 0.075 * (1.2 - t * 0.5)
            c.fillStyle = Qt.rgba(h.far.r + (h.near.r - h.far.r) * t, h.far.g + (h.near.g - h.far.g) * t, h.far.b + (h.near.b - h.far.b) * t, 1)
            c.beginPath(); c.moveTo(0, height)
            for (var x = 0; x <= width + 8; x += 8) { var u = x / width * (3 + k) + h.seed * (k + 1) * 1.7; c.lineTo(x, y0 - amp * (Math.sin(u * 1.3) * 0.6 + Math.sin(u * 3.1 + k) * 0.28 + Math.sin(u * 7.3) * 0.09)) }
            c.lineTo(width, height); c.closePath(); c.fill()
        }
    }
}
