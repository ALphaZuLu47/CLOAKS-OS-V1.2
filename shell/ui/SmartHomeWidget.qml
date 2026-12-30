import QtQuick
import "../design"
import "../client"

// Favourite devices as tiles. Big: the lights together, a thermostat ring, then the rest.
WidgetFrame {
    id: w
    title: "Favorites"
    readonly property bool big: height > 300 && width > 480
    readonly property var favs: { var f = HomeStore.devices.filter(function(d) { return d.favorite })
                                  return f.length ? f : HomeStore.devices.filter(function(d) { return d.caps.power || d.caps.lock || d.caps.cover || d.kind === "thermostat" || d.caps.contact }) }
    readonly property var heat: big ? favs.filter(function(d) { return d.kind === "thermostat" })[0] || HomeStore.kind("thermostat")[0] || null : null
    readonly property string room: { var best = "", n = 0; HomeStore.rooms.forEach(function(r) { var k = HomeStore.kind("light", r.name).length; if (k > n) { n = k; best = r.name } }); return best }
    readonly property var lamps: big ? HomeStore.kind("light", room) : []
    // Favourites first, then anything else worth a tile, so the card is always full
    readonly property var rest: { var o = favs.concat(HomeStore.devices.filter(function(d) { return favs.indexOf(d) < 0 && (d.caps.power || d.caps.lock || d.caps.cover || d.caps.connected || d.caps.contact || d.caps.motion) }))
                                  return o.filter(function(d) { return !w.heat || d.id !== w.heat.id }) }
    note: HomeStore.lit().length ? HomeStore.lit().length + (HomeStore.lit().length === 1 ? " light on" : " lights on") : ""
    signal openApp(string id)
    action: Row { spacing: Theme.s2
        Repeater { model: w.width > 480 ? HomeStore.scenes.slice(0, 2) : []
            CButton { height: 36; text: modelData.name; onClicked: HomeStore.activate(modelData) } }
        CButton { visible: w.width > 300 && HomeStore.lit().length > 0; height: 36; text: "All off"; onClicked: HomeStore.allLights(false) } }
    readonly property int across: Math.max(big ? 4 : 2, Math.round(width / 175))
    readonly property real cw: (area.width - Theme.s2 * (across - 1)) / across
    Item { id: area; anchors.fill: parent
        RoomLights { id: lamps; visible: w.lamps.length > 0; width: w.cw * 2 + Theme.s2; height: parent.height * 0.66; lights: w.lamps; label: w.room }
        Loader { id: heat; active: !!w.heat; width: w.cw * 2 + Theme.s2; height: parent.height * 0.66; x: lamps.visible ? lamps.width + Theme.s2 : 0
            sourceComponent: Thermostat { device: w.heat; onDetails: w.openApp("cloak.home") } }
        // Tiles fill what is left: beside the two big controls, then below them
        readonly property int used: (lamps.visible ? 2 : 0) + (heat.active ? 2 : 0)
        readonly property int beside: w.big ? Math.max(0, w.across - used) * 2 : 0
        readonly property real below: used ? lamps.height + Theme.s2 : 0
        readonly property int rows: Math.max(1, Math.floor((height - below + Theme.s2) / 92))
        readonly property real th: (height - below - Theme.s2 * (rows - 1)) / rows
        Repeater { model: w.rest.slice(0, area.beside + area.rows * w.across)
            DeviceTile {
                readonly property bool up: index < area.beside
                readonly property int n: up ? index : index - area.beside
                compact: true; device: modelData; enabled: !w.editing; width: w.cw
                height: up ? (lamps.height - Theme.s2) / 2 : area.th
                x: up ? (area.used + Math.floor(n / 2)) * (w.cw + Theme.s2) : (n % w.across) * (w.cw + Theme.s2)
                y: up ? (n % 2) * (height + Theme.s2) : area.below + Math.floor(n / w.across) * (height + Theme.s2)
                onDetails: w.openApp("cloak.home") } }
        CText { visible: HomeStore.loaded && HomeStore.devices.length === 0; text: "No devices yet. Tap to add your first light, lock or sensor."; secondary: true; width: parent.width; wrapMode: Text.WordWrap }
    }
}
