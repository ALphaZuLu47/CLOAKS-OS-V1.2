import QtQuick
import "../design"
import "../client"

// One device. Lights and other switches fill with their own colour while on; the dots open every control.
Rectangle {
    id: t
    property var device
    property bool compact: false
    signal details()
    readonly property var glow: HomeStore.glow(device)
    readonly property bool lit: glow !== null
    readonly property color ink: lit ? Theme.inkOn(glow) : Theme.textPrimary
    readonly property bool tappable: !!(device.caps.power || device.caps.connected || device.caps.cover)
    implicitHeight: compact ? 88 : 116
    radius: Theme.radiusTile
    opacity: device.available ? 1 : 0.5
    color: lit ? glow : area.pressed ? Theme.pressed : Theme.tile
    border.width: Theme.borderWidth; border.color: lit ? glow : Theme.borderColor
    Behavior on color { ColorAnimation { duration: Theme.quick } }
    Rectangle { visible: t.lit && !Theme.hardShadow; anchors.fill: parent; radius: t.radius
                gradient: Gradient { GradientStop { position: 0; color: "#33FFFFFF" } GradientStop { position: 1; color: "#00FFFFFF" } } }
    // How bright, how open: a line along the bottom
    Rectangle { visible: t.lit && (t.device.state.brightness !== undefined || t.device.state.position !== undefined); x: Theme.s3; anchors.bottom: parent.bottom; anchors.bottomMargin: 7
                width: (parent.width - Theme.s3 * 2) * HomeStore.percent(t.device) / 100; height: 3; radius: 1.5; color: t.ink; opacity: 0.45 }
    MouseArea { id: area; anchors.fill: parent; cursorShape: Qt.PointingHandCursor; acceptedButtons: Qt.LeftButton | Qt.RightButton
                onClicked: (m) => m.button === Qt.LeftButton && t.tappable && t.device.available ? HomeStore.toggle(t.device) : t.details()
                onPressAndHold: t.details() }
    activeFocusOnTab: visible
    Keys.onReturnPressed: t.tappable ? HomeStore.toggle(t.device) : t.details(); Keys.onSpacePressed: t.tappable ? HomeStore.toggle(t.device) : t.details()
    FocusRing { visible: t.activeFocus && Input.keyNav }
    Column {
        x: Theme.s3; y: Theme.s3 - 2; width: parent.width - Theme.s3 * 2; spacing: 0
        CText { text: t.device.name; width: parent.width; color: t.ink; font.weight: Font.DemiBold; font.pixelSize: Theme.sizeBody - (t.compact ? 1 : 0) }
        CText { text: HomeStore.summary(t.device); width: parent.width; font.pixelSize: Theme.sizeSmall + 1; color: t.lit ? Theme.fade(t.ink, 0.72) : Theme.textSecondary }
    }
    Rectangle { visible: t.height > 74; x: Theme.s3 - 2; anchors.bottom: parent.bottom; anchors.bottomMargin: t.compact ? 10 : 14; width: 30; height: 30; radius: 15
                color: HomeStore.calm(t.device) && !Theme.restrained ? Theme.fade(Theme.good, 0.22) : "transparent"
                Icon { anchors.centerIn: parent; name: HomeStore.icon(t.device); size: 22; on: t.lit ? t.glow : null } }
    Column { anchors.right: parent.right; anchors.rightMargin: Theme.s4; anchors.bottom: parent.bottom; anchors.bottomMargin: t.compact ? 15 : 18; spacing: 4
        Repeater { model: 3; Rectangle { width: 4; height: 4; radius: 2; color: t.ink; opacity: 0.7 } } }
    MouseArea { anchors.right: parent.right; anchors.bottom: parent.bottom; width: 48; height: 48; cursorShape: Qt.PointingHandCursor; onClicked: t.details() }
}
