import QtQuick

// Rain or snow: a set of drops that each fall, drift and start again.
Item {
    id: f
    property bool moving: true
    property string kind: "rain"         // rain | snow
    property int count: kind === "rain" ? 70 : 90
    property color tint: "#DCE8FF"
    Repeater { model: f.count
        Rectangle {
            id: d
            readonly property real a: ((index * 7919) % 1009) / 1009
            readonly property real b: ((index * 104729) % 997) / 997
            readonly property bool rain: f.kind === "rain"
            readonly property real far: 0.45 + b * 0.55
            width: rain ? 1.4 * far : 2 + far * 4.5; height: rain ? 16 + 34 * far : width; radius: width / 2
            color: f.tint; opacity: rain ? 0.1 + 0.26 * far : 0.25 + 0.6 * far
            rotation: rain ? 6 : 0
            property real t: (index * 0.618) % 1
            x: a * f.width + (rain ? -t * 60 : Math.sin(t * 6.28 + index) * 28 * far); y: -60 + t * (f.height + 120)
            NumberAnimation on t { from: (index * 0.618) % 1; to: (index * 0.618) % 1 + 1; duration: d.rain ? 700 + (1 - d.far) * 1100 : 9000 + (1 - d.far) * 16000; loops: Animation.Infinite; running: f.moving }
            onTChanged: if (t > 1) y = -60 + (t - 1) * (f.height + 120); else y = -60 + t * (f.height + 120)
        } }
}
