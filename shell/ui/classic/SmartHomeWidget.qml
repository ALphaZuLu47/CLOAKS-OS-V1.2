import QtQuick
import "../../design"
import "../../client"

// Dashboard widget: favourite devices (or the first few) as quick toggles, plus scenes.
WidgetFrame {
    id: w
    title: "Home"
    icon: "home"
    readonly property var picks: { var f = HomeStore.devices.filter(function(d) { return d.favorite })
                                   return (f.length ? f : HomeStore.devices.filter(function(d) { return d.caps.power || d.caps.lock })).slice(0, 4) }
    Column {
        width: parent.width; spacing: Theme.s2
        Row {
            id: row; width: parent.width; spacing: Theme.s2
            Repeater { model: w.picks
                Rectangle {
                    width: (row.width - Theme.s2 * 3) / 4; height: 74; radius: Theme.radiusControl
                    readonly property bool on: HomeStore.isOn(modelData)
                    color: on ? Theme.accent : Theme.raised
                    opacity: modelData.available ? 1 : 0.5
                    Column { anchors.centerIn: parent; spacing: 2; width: parent.width - 8
                        Icon { name: HomeStore.icon(modelData); size: 22; onAccent: parent.parent.on; anchors.horizontalCenter: parent.horizontalCenter }
                        CText { text: modelData.name; role: "small"; width: parent.width; elide: Text.ElideRight; horizontalAlignment: Text.AlignHCenter
                                color: parent.parent.on ? Theme.textOnAccent : Theme.textPrimary } }
                    MouseArea { anchors.fill: parent; enabled: !w.editing
                                onClicked: modelData.caps.lock ? w.clicked() : HomeStore.toggle(modelData) } } }
            CText { visible: w.picks.length === 0; text: "No devices yet. Tap to add one."; secondary: true }
        }
        Flow { width: parent.width; spacing: Theme.s2; clip: true; height: 44
            Repeater { model: HomeStore.scenes.slice(0, 4)
                CButton { text: modelData.name; kind: "quiet"; height: 40; onClicked: HomeStore.activate(modelData) } } }
    }
}
