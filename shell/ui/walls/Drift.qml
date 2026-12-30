import QtQuick

// Moves its content slowly round an oval, forever, while `moving`.
Item {
    id: d
    property bool moving: true
    property real dx: 80
    property real dy: 50
    property int time: 40000
    property real phase: 0
    default property alias content: box.data
    property real a: phase
    NumberAnimation on a { from: d.phase; to: d.phase + Math.PI * 2; duration: d.time; loops: Animation.Infinite; running: d.moving }
    Item { id: box; x: Math.cos(d.a) * d.dx; y: Math.sin(d.a) * d.dy }
}
