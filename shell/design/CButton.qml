import QtQuick

// kind: "primary" (silver fill) | "secondary" (raised) | "quiet" (text only) | "danger"
Rectangle {
    id: b
    property string text: ""
    property string icon: ""
    property string kind: "secondary"
    property bool busy: false
    signal clicked()
    implicitHeight: Theme.touchTarget
    implicitWidth: Math.max(Theme.touchTarget, row.implicitWidth + Theme.s5 * 2)
    radius: Theme.radiusControl
    border.width: Theme.hardShadow && kind !== "quiet" ? 2 : 0
    border.color: Theme.textPrimary
    opacity: enabled ? 1 : 0.4
    readonly property bool hot: hov.hovered && Input.pointerMode
    color: kind === "primary" ? (area.pressed ? Qt.darker(Theme.accent, 1.15) : hot ? Qt.lighter(Theme.accent, 1.1) : Theme.accent)
         : kind === "quiet" ? (area.pressed ? Theme.pressed : hot ? Theme.raised : "transparent")
         : kind === "danger" ? (area.pressed ? Qt.darker("#3A1F1B", 1.2) : hot ? Qt.lighter("#3A1F1B", 1.25) : "#3A1F1B")
         : (area.pressed || hot ? (Theme.vivid ? Theme.mix(Theme.tile, Theme.textPrimary, 0.1) : Theme.pressed) : Theme.vivid ? Theme.tile : Theme.raised)
    // Keyboard: Tab reaches every button; Enter or Space presses it
    activeFocusOnTab: enabled && visible
    Keys.onReturnPressed: if (!b.busy) b.clicked()
    Keys.onEnterPressed: if (!b.busy) b.clicked()
    Keys.onSpacePressed: if (!b.busy) b.clicked()
    FocusRing { visible: b.activeFocus && Input.keyNav }
    Behavior on color { ColorAnimation { duration: Theme.quick } }
    Row {
        id: row
        anchors.centerIn: parent
        spacing: Theme.s2
        Icon {
            visible: b.icon !== ""
            name: b.icon
            onAccent: b.kind === "primary"
            size: 20
            anchors.verticalCenter: parent.verticalCenter
        }
        CText {
            text: b.busy ? "…" : b.text
            visible: b.text !== ""
            font.weight: Font.Medium
            color: b.kind === "primary" ? Theme.textOnAccent : b.kind === "danger" ? Theme.critical : Theme.textPrimary
            anchors.verticalCenter: parent.verticalCenter
        }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        anchors.margins: -4   // slightly larger hit area than the visible button
        cursorShape: Qt.PointingHandCursor
        onClicked: if (!b.busy) b.clicked()
    }
    HoverHandler { id: hov }
}
