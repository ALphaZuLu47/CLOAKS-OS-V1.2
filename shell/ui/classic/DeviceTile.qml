import QtQuick
import "../../design"
import "../../client"

// One device: tap toggles it (lights, plugs, speakers, blinds), the corner opens all controls.
Card {
    id: t
    property var device
    property bool compact: false
    signal details()
    readonly property bool on: HomeStore.isOn(device)
    readonly property bool tappable: !!(device.caps.power || device.caps.connected || device.caps.cover)
    height: compact ? 96 : 132
    padding: Theme.s4
    clickable: true
    onClicked: tappable && device.available ? HomeStore.toggle(device) : t.details()
    opacity: device.available ? 1 : 0.55

    // A lit device glows in its own colour (or the accent); alarms go red.
    Rectangle {
        anchors.fill: parent; anchors.margins: -t.padding
        radius: Theme.radiusCard; z: -1
        visible: t.on || HomeStore.alarm(device)
        color: HomeStore.alarm(device) ? Theme.critical : (device.state.color && device.state.power ? device.state.color : Theme.accent)
        opacity: HomeStore.alarm(device) ? 0.28 : 0.14
    }
    Column {
        width: parent.width; spacing: t.compact ? Theme.s1 : Theme.s2
        Row {
            width: parent.width
            Rectangle {
                width: t.compact ? 36 : 44; height: width; radius: Theme.buttonShape === "pill" ? width / 2 : Theme.radiusControl
                color: t.on ? Theme.accent : Theme.raised
                Icon { anchors.centerIn: parent; name: HomeStore.icon(t.device); size: t.compact ? 20 : 24; onAccent: t.on }
            }
            Item { width: parent.width - (t.compact ? 36 : 44) - 40; height: 1 }
            IconButton { icon: "forward"; width: 40; height: 40; opacity: 0.6; onClicked: t.details() }
        }
        CText { text: t.device.name; role: "heading"; width: parent.width; elide: Text.ElideRight; font.pixelSize: Theme.sizeBody }
        CText { text: HomeStore.summary(t.device) + (t.compact || !t.device.room ? "" : "  ·  " + t.device.room)
                role: "small"; secondary: true; width: parent.width; elide: Text.ElideRight
                color: HomeStore.alarm(t.device) ? Theme.critical : Theme.textSecondary }
    }
}
