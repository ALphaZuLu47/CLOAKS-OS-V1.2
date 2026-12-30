import QtQuick
import "../design"
import "../client"

WidgetFrame {
    id: w
    title: "Cameras"
    readonly property var cams: House.now ? House.now.cameras : []
    signal openApp(string id)
    Component.onCompleted: House.watchers += 1
    Component.onDestruction: House.watchers -= 1
    readonly property int across: Math.min(Math.max(1, cams.length), width > 480 ? 2 : 1)
    readonly property int down: Math.max(1, Math.min(Math.ceil(cams.length / across), Math.floor(height / 170)))
    Grid { id: g; anchors.fill: parent; columns: w.across; spacing: Theme.s2
        Repeater { model: w.cams.slice(0, w.across * w.down)
            CameraTile { camera: modelData; width: (g.width - Theme.s2 * (w.across - 1)) / w.across; height: (g.height - Theme.s2 * (w.down - 1)) / w.down; onClicked: w.openApp("cloak.live") } } }
    Column { visible: w.cams.length === 0; anchors.verticalCenter: parent.verticalCenter; width: parent.width; spacing: Theme.s2
        CText { text: Api.can("home:locks") ? "No cameras yet. Add one in Live Home and its picture shows here." : "Cameras are for the adults in the house."; secondary: true; width: parent.width; wrapMode: Text.WordWrap }
        CButton { visible: Api.can("home:admin"); text: "Open Live Home"; onClicked: w.openApp("cloak.live") } }
}
