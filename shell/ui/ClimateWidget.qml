import QtQuick
import "../design"
import "../client"

WidgetFrame {
    id: w
    readonly property var list: HomeStore.kind("thermostat")
    property int at: 0
    readonly property var temps: HomeStore.devices.filter(function(d) { return d.kind !== "thermostat" && d.state.temperature !== undefined })
    signal openApp(string id)
    padding: list.length && height < 300 && width < 480 ? Theme.s2 : Theme.s4
    Row { anchors.fill: parent; spacing: Theme.s2; visible: w.list.length > 0
        Repeater { model: w.width > 480 ? w.list.slice(0, 2) : w.list.slice(0, 1)
            Thermostat { width: w.width > 480 ? (w.width - w.padding * 2 - Theme.s2) / 2 : w.width - w.padding * 2; height: w.height > 300 ? Math.min(width, parent.height * 0.72) : parent.height; device: modelData; onDetails: w.openApp("cloak.home") } } }
    Column { visible: w.height > 300 && w.list.length > 0; anchors.bottom: parent.bottom; width: parent.width; spacing: Theme.s1
        Repeater { model: w.temps.slice(0, 3)
            Item { width: parent.width; height: 30; CText { text: modelData.room || modelData.name; secondary: true; anchors.verticalCenter: parent.verticalCenter } CText { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: HomeStore.deg(modelData.state.temperature); font.weight: Font.DemiBold } } } }
    CText { visible: w.list.length === 0; text: "Add a thermostat in Home and it shows up here."; secondary: true; width: parent.width; wrapMode: Text.WordWrap }
}
