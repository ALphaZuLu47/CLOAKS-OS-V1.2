import QtQuick

// A soft ball of light. Painted small once and stretched, so it costs almost nothing to move.
Canvas {
    id: g
    property color tint: "#6FA8FF"
    property real strength: 0.6
    property real size: 600
    property real tall: size             // taller than wide for curtains of light
    width: 128; height: 128
    transform: Scale { xScale: g.size / 128; yScale: g.tall / 128 }
    smooth: true
    onTintChanged: requestPaint(); onStrengthChanged: requestPaint()
    onPaint: {
        var c = getContext("2d"), q = c.createRadialGradient(64, 64, 0, 64, 64, 64); c.reset()
        for (var i = 0; i <= 8; i++) { var t = i / 8, a = g.strength * Math.pow(Math.cos(t * Math.PI / 2), 2); q.addColorStop(t, Qt.rgba(g.tint.r, g.tint.g, g.tint.b, a)) }
        c.fillStyle = q; c.fillRect(0, 0, 128, 128)
    }
}
