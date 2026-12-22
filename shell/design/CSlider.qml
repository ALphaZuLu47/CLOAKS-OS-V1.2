import QtQuick

// A touch slider. `moved` fires continuously; `released` once the finger lifts.
Item {
    id: s
    property real from: 0
    property real to: 100
    property real value: 50
    signal moved(real value)
    signal released(real value)
    implicitHeight: Theme.touchTarget
    implicitWidth: 320
    readonly property real frac: (value - from) / (to - from)
    Rectangle {
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width; height: 6; radius: 3; color: Theme.divider
        Rectangle { width: parent.width * s.frac; height: parent.height; radius: 3; color: Theme.accent }
    }
    Rectangle {
        width: 28; height: 28; radius: 14; color: Theme.textPrimary
        x: s.frac * (s.width - width)
        anchors.verticalCenter: parent.verticalCenter
    }
    MouseArea {
        anchors.fill: parent
        function update(mx) {
            var f = Math.max(0, Math.min(1, mx / width))
            s.value = Math.round(s.from + f * (s.to - s.from))
            s.moved(s.value)
        }
        onPressed: (m) => update(m.x)
        onPositionChanged: (m) => update(m.x)
        onReleased: s.released(s.value)
    }
}
