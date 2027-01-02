import QtQuick

// A thermostat ring: drag round it to set a value. `moved` while turning, `released` at the end.
Item {
    id: d
    readonly property bool sliding: true          // holding a finger here means turning or sliding it, not picking up the widget
    property real from: 0
    property real to: 100
    property real step: 1
    property real value: 50
    property real now: NaN                 // a tick for the measured value
    property color color: Theme.accent
    property bool live: true               // can be turned
    property bool filled: live              // shows how far along it is
    property real thick: Math.max(10, width * 0.085)
    default property alias middle: mid.data
    signal moved(real value)
    signal released(real value)
    readonly property real frac: Math.max(0, Math.min(1, (value - from) / (to - from)))
    onFracChanged: ring.requestPaint()
    onColorChanged: ring.requestPaint()
    onNowChanged: ring.requestPaint()
    Connections { target: Theme; function onWellChanged() { ring.requestPaint() } }
    Canvas {
        id: ring
        anchors.fill: parent
        onPaint: {
            var c = getContext("2d"), r = width / 2 - d.thick / 2 - 2, m = width / 2, a0 = Math.PI * 0.75, span = Math.PI * 1.5
            c.reset(); c.lineCap = "round"; c.lineWidth = d.thick
            c.strokeStyle = Theme.well; c.beginPath(); c.arc(m, m, r, a0, a0 + span); c.stroke()
            if (d.filled) {
                var g = c.createLinearGradient(0, height, width, 0)
                g.addColorStop(0, Theme.mix(d.color, "#FFFFFF", 0.35)); g.addColorStop(1, d.color)
                c.strokeStyle = g; c.beginPath(); c.arc(m, m, r, a0, a0 + span * Math.max(0.004, d.frac)); c.stroke()
            }
            if (!isNaN(d.now)) {
                var t = a0 + span * Math.max(0, Math.min(1, (d.now - d.from) / (d.to - d.from)))
                c.strokeStyle = Theme.textPrimary; c.lineWidth = 3; c.beginPath()
                c.moveTo(m + (r - d.thick * 0.5) * Math.cos(t), m + (r - d.thick * 0.5) * Math.sin(t))
                c.lineTo(m + (r + d.thick * 0.5) * Math.cos(t), m + (r + d.thick * 0.5) * Math.sin(t)); c.stroke()
            }
        }
        onWidthChanged: requestPaint()
    }
    Rectangle {   // the handle
        visible: d.live
        readonly property real t: Math.PI * (0.75 + 1.5 * d.frac)
        readonly property real r: d.width / 2 - d.thick / 2 - 2
        width: d.thick - 4; height: width; radius: width / 2; color: "#FFFFFF"
        x: d.width / 2 + r * Math.cos(t) - width / 2; y: d.width / 2 + r * Math.sin(t) - width / 2
    }
    MouseArea {
        anchors.fill: parent; enabled: d.live; preventStealing: true
        property bool on: false
        function take(m) {
            var x = m.x - width / 2, y = m.y - height / 2, a = Math.atan2(y, x) - Math.PI * 0.75
            while (a < 0) a += Math.PI * 2
            if (a > Math.PI * 1.5) a = a > Math.PI * 1.75 ? 0 : Math.PI * 1.5
            d.value = Math.round((d.from + a / (Math.PI * 1.5) * (d.to - d.from)) / d.step) * d.step; d.moved(d.value)
        }
        // Only the ring turns: the middle keeps its own buttons
        onPressed: (m) => { var q = Math.hypot(m.x - width / 2, m.y - height / 2); on = q > width / 2 - d.thick * 2.2 && q < width / 2 + 8; m.accepted = on; if (on) take(m) }
        onPositionChanged: (m) => { if (on) take(m) }
        onReleased: { if (on) d.released(d.value); on = false }
    }
    Item { id: mid; anchors.fill: parent; anchors.margins: d.thick * 2 }
}
