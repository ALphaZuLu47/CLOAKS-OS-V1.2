import QtQuick

// A tall light slider: fill it up for brighter, tap the bulb for on and off.
Item {
    id: p
    readonly property bool sliding: true          // holding a finger here means turning or sliding it, not picking up the widget
    property real value: 0
    property bool on: value > 0
    property color color: Theme.lamp
    property string icon: "bulb"
    signal released(real value)
    signal tapped()
    readonly property real shown: area.pressed && area.dragging ? area.live : (on ? Math.max(value, 1) : 0)
    implicitWidth: 76; implicitHeight: 180
    Rectangle { id: well; anchors.fill: parent; radius: Theme.buttonShape === "square" ? Theme.radiusControl : Math.min(width / 2, 40); color: Theme.well }
    Rectangle {
        id: fill
        anchors.bottom: parent.bottom; width: parent.width
        height: p.shown > 0 ? Math.max(width * 0.72, p.height * p.shown / 100) : 0
        visible: height > 0; radius: well.radius
        gradient: Gradient { GradientStop { position: 0; color: Theme.mix(p.color, "#FFFFFF", 0.28) } GradientStop { position: 1; color: p.color } }
        Behavior on height { enabled: !area.pressed; NumberAnimation { duration: Theme.panel; easing.type: Easing.OutCubic } }
        Rectangle { width: 26; height: 4; radius: 2; color: Theme.inkOn(p.color); opacity: 0.35; anchors.horizontalCenter: parent.horizontalCenter; y: 8; visible: parent.height > 60 }
    }
    Icon { name: p.icon; size: Math.min(30, p.width * 0.42); on: p.shown > 0 ? p.color : null; anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; anchors.bottomMargin: Theme.s4 }
    MouseArea {
        id: area
        anchors.fill: parent; preventStealing: true; cursorShape: Qt.PointingHandCursor
        property real live: 0; property real y0: 0; property bool dragging: false
        onPressed: (m) => { y0 = m.y; dragging = false; live = p.value }
        onPositionChanged: (m) => { if (Math.abs(m.y - y0) > 6) dragging = true; if (dragging) live = Math.round(Math.max(0, Math.min(1, 1 - m.y / height)) * 100) }
        onReleased: { if (dragging) p.released(live); else p.tapped(); dragging = false }
    }
}
