import QtQuick
import "../design"
import "../client"

// One room's lights. Tap the room name to go to the next room.
WidgetFrame {
    id: w
    title: rooms.length ? rooms[Math.min(at, rooms.length - 1)] : "Lights"
    property int at: 0
    readonly property var rooms: HomeStore.rooms.map(function(r) { return r.name }).filter(function(n) { return HomeStore.kind("light", n).length > 0 })
    readonly property var lights: HomeStore.kind("light", rooms.length ? title : undefined)
    signal openApp(string id)
    action: Row { spacing: Theme.s1
        IconButton { visible: w.rooms.length > 1; width: 36; height: 36; icon: "forward"; filled: true; onClicked: w.at = (w.at + 1) % w.rooms.length }
        CButton { height: 36; text: HomeStore.lit(w.title).length ? "Off" : "On"; onClicked: HomeStore.allLights(HomeStore.lit(w.title).length === 0, w.title) } }
    RoomLights { id: all; visible: w.lights.length > 0; lights: w.lights; label: "All lights"
        width: w.width > 480 ? parent.width * 0.48 : parent.width; height: w.width > 480 || w.height < 300 ? parent.height : parent.height * 0.62 }
    Grid { id: g; visible: w.width > 480 || w.height > 300
        x: w.width > 480 ? all.width + Theme.s2 : 0; y: w.width > 480 ? 0 : all.height + Theme.s2; width: parent.width - x; columns: 2; spacing: Theme.s2
        readonly property int rows: Math.max(1, Math.floor((parent.height - y + Theme.s2) / 78))
        readonly property real th: (parent.height - y - Theme.s2 * (rows - 1)) / rows
        Repeater { model: w.lights.slice(0, g.rows * 2)
            DeviceTile { compact: true; width: (g.width - Theme.s2) / 2; height: g.th; device: modelData; onDetails: w.openApp("cloak.home") } } }
    CText { visible: w.lights.length === 0; text: "Add a light in Home and it shows up here."; secondary: true; width: parent.width; wrapMode: Text.WordWrap }
}
