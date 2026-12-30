import QtQuick

// Night sky: drawn once, with some stars that twinkle.
Item {
    id: s
    property bool moving: true
    property int count: 420
    property real low: 1                 // how far down the stars go (1 = whole height)
    property real bright: 1
    Canvas { anchors.fill: parent; onWidthChanged: requestPaint()
        onPaint: { var c = getContext("2d"), z = 7; c.reset(); function r() { z = z * 48271 % 2147483647; return z / 2147483647 }
            for (var i = 0; i < s.count; i++) { var x = r() * width, y = Math.pow(r(), 1.25) * height * s.low, k = r(), q = k > 0.97 ? 1.7 : k > 0.8 ? 1.05 : 0.6
                c.fillStyle = Qt.rgba(0.82 + r() * 0.18, 0.88 + r() * 0.1, 1, (0.25 + r() * 0.7) * s.bright * (1 - y / height / s.low * 0.6)); c.beginPath(); c.arc(x, y, q, 0, 7); c.fill() } } }
    Repeater { model: 16
        Rectangle { readonly property real q: ((index * 73) % 97) / 97; x: s.width * (((index * 137) % 101) / 101); y: s.height * s.low * q * 0.85; width: index % 4 ? 2 : 3; height: width; radius: width / 2; color: "#FFFFFF"; opacity: 0.8 * s.bright
            SequentialAnimation on opacity { running: s.moving; loops: Animation.Infinite; NumberAnimation { to: 0.15; duration: 1400 + (index * 531) % 2600; easing.type: Easing.InOutSine } NumberAnimation { to: 0.95 * s.bright; duration: 1700 + (index * 317) % 2300; easing.type: Easing.InOutSine } } } }
}
