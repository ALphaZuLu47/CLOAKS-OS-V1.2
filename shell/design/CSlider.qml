import QtQuick

// A touch slider. `moved` fires continuously; `released` once the finger lifts.
Item {
    id: s
    readonly property bool sliding: true          // holding a finger here means turning or sliding it, not picking up the widget
    property real from: 0
    property real to: 100
    property real value: 50
    property bool bare: false            // only the handle: something else draws the track
    signal moved(real value)
    signal released(real value)
    implicitHeight: Theme.touchTarget
    implicitWidth: 320
    readonly property real frac: (value - from) / (to - from)
    Rectangle {
        visible: !s.bare
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width; height: Theme.vivid ? 16 : 6; radius: height / 2; color: Theme.vivid ? Theme.tile : Theme.divider
        Rectangle { width: Theme.vivid ? Math.max(28, s.frac * (parent.width - 28) + 28) : parent.width * s.frac; height: parent.height; radius: height / 2; color: Theme.accent }
    }
    Rectangle {
        width: 28; height: 28; radius: 14; color: Theme.textPrimary
        border.width: Theme.vivid ? 2 : 0; border.color: Theme.fade(Theme.background, 0.5)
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
