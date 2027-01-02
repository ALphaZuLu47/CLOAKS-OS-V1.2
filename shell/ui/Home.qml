import QtQuick
import "../design"
import "../client"

// CLOAK HOME: status bar, a grid of cards, and the apps along the bottom or down the side.
Item {
    id: home
    readonly property Item home_: home
    signal openApp(string id)
    signal openLauncher()
    signal openAssistant()
    property bool editing: false
    readonly property var ready: [{ type: "clock", size: "s" }, { type: "home", size: "x" }, { type: "calendar", size: "t" }, { type: "weather", size: "s" }, { type: "live", size: "s" },
        { type: "foryou", size: "t" }, { type: "lights", size: "l" }, { type: "climate", size: "m" }, { type: "tasks", size: "m" }, { type: "notes", size: "m" },
        { type: "nowplaying", size: "s" }, { type: "timers", size: "s" }, { type: "notifications", size: "s" }]
    // Until it is rearranged: the ready-made screen, plus any app or extension widgets added in the original look
    readonly property var layout: Api.settings["dashboard.tiles"] || ready.concat((Api.settings["dashboard.layout"] || []).filter(function(w) { return /^(app|ext):/.test(w.type) }))
    // a screen standing up (portrait) gets two columns at most, so widgets stay readable
    readonly property int cols: home.height > home.width ? Math.min(2, Theme.columns) : Theme.columns
    readonly property int gap: Theme.s4
    // The widgets on screen, in order. Kept apart from the setting so that one can be carried about without the rest being made again.
    ListModel { id: tiles }
    property int changes: 0
    function arrangement() { var o = []; for (var i = 0; i < tiles.count; i++) { var t = tiles.get(i), w = { type: t.type, size: t.size }; if (t.look) w.look = t.look; o.push(w) } return o }
    function sync() {
        if (carried) return
        var want = layout
        for (var i = 0; i < want.length; i++) {
            var type = real(want[i].type), j = i
            while (j < tiles.count && tiles.get(j).type !== type) j++
            if (j === tiles.count) tiles.insert(i, { type: type, size: want[i].size, look: want[i].look || "" })
            else { if (j !== i) tiles.move(j, i, 1); tiles.set(i, { size: want[i].size, look: want[i].look || "" }) }
        }
        if (tiles.count > want.length) tiles.remove(want.length, tiles.count - want.length)
        changes++
    }
    onLayoutChanged: sync()
    // CLOAK's own apps as widgets: the real thing, not a button that opens them
    readonly property var widgetFor: ({ "app:cloak.tasks": "tasks", "app:cloak.notes": "notes", "app:cloak.calendar": "calendar", "app:cloak.weather": "weather", "app:cloak.timers": "timers",
        "app:cloak.notifications": "notifications", "app:cloak.media": "nowplaying", "app:cloak.podcasts": "podcasts", "app:cloak.home": "home", "app:cloak.live": "live" })
    function real(type) { return widgetFor[type] || type }
    // How a widget can look, besides its own way
    function looks(type) {
        var clear = ["clear", "Clear"], tint = ["tint", "Colored"]
        return ({ live: [["", "3D"], ["clear", "3D, no card"], ["plan", "Floor plan"]], weather: [["", "Sky"], ["card", "Card"], ["tint", "Colored"], clear],
                  nowplaying: [["", "Cover"], ["card", "Card"], clear], clock: [["", "Digital"], ["analog", "Clock face"], tint, clear] })[type] || [["", "Card"], tint, clear]
    }
    readonly property real colW: (dash.width - gap * (cols - 1)) / cols

    readonly property var appFor: ({ weather: "cloak.weather", calendar: "cloak.calendar", tasks: "cloak.tasks",
                                     notes: "cloak.notes", timers: "cloak.timers", notifications: "cloak.notifications", clock: "cloak.timers",
                                     nowplaying: "cloak.media", media: "", podcasts: "cloak.podcasts", home: "cloak.home", live: "cloak.live", foryou: "", lights: "cloak.home", climate: "cloak.home", cameras: "cloak.live" })
    readonly property var allTypes: ["clock", "weather", "calendar", "tasks", "notes", "timers", "notifications", "nowplaying", "media", "podcasts", "home", "live", "foryou", "lights", "climate", "cameras"]
    readonly property var labels: ({ nowplaying: "Now playing", media: "Watch and listen", home: "Favorites", live: "Live Home", foryou: "For you" })
    // ---- the grid: rows of 40 with a gap of 16, each card in the first place it fits ----
    readonly property int unit: 40
    function span(sz) { return sz === "w" ? cols : sz === "l" || sz === "x" ? Math.min(2, cols) : 1 }
    function rows(w) { return w.size === "s" || (w.size === "w" && w.type === "clock") ? 3 : w.size === "t" || w.size === "x" ? 8 : 4 }
    function pack(list) {                // where each one goes
        var full = [], out = []
        function free(x, y, w, h) { for (var j = y; j < y + h; j++) for (var i = x; i < x + w; i++) if (full[j * 8 + i]) return false; return true }
        list.forEach(function(it) {
            var w = home.span(it.size), h = home.rows(it), y = 0, x = 0, found = false
            for (y = 0; !found; y++) for (x = 0; x + w <= home.cols; x++) if (free(x, y, w, h)) { found = true; break }
            y -= 1
            for (var j = y; j < y + h; j++) for (var i = x; i < x + w; i++) full[j * 8 + i] = true
            out.push({ x: x, y: y, w: w, h: h })
        })
        return out
    }
    readonly property var spots: { changes; cols; return home ? pack(arrangement()) : [] }
    function wide(n) { return n * (colW + gap) - gap }
    function high(n) { return n * (unit + gap) - gap }
    readonly property int gridRows: spots.reduce(function(a, s) { return Math.max(a, s.y + s.h) }, 0)

    // Every installed app, so any of them can have a widget ("app:<id>")
    property var apps: []
    function loadApps() { Api.get("/apps", function(ok, d) { if (ok && home) home.apps = d.cloak.concat(d.desktop) }) }
    function appInfo(id) { return apps.filter(function(a) { return a.id === id })[0] || null }
    function openFor(type) {
        if (type === "nowplaying" && Media.app) return Media.app
        if (type.indexOf("app:") !== 0) return appFor[type] || ""
        var a = appInfo(type.slice(4))
        return !a ? "" : a.kind === "desktop" ? "desktop:" + a.id : a.id
    }
    function appsToAdd() { changes; return apps.filter(function(a) { return !widgetFor["app:" + a.id] && !home.arrangement().some(function(w) { return w.type === "app:" + a.id }) }) }
    Component.onCompleted: { sync(); loadApps() }
    Connections { target: Api; function onEvent(topic) { if (topic === "apps.changed") home.loadApps() } }

    // ---- changing it ----
    // The arrangement from before the last round of changes is kept too, so "Revert to previous" works during and after editing.
    readonly property var previous: Api.settings["dashboard.tiles_previous"] || null
    property bool changed: false           // since editing started
    property bool reverted: false
    onEditingChanged: if (editing) { changed = false; reverted = false; loadApps() } else { picker.close(); put() }
    function store(l) {
        if (!changed) { changed = true; Api.setSetting("dashboard.tiles_previous", { tiles: Api.settings["dashboard.tiles"] || null }) }
        reverted = false; Api.setSetting("dashboard.tiles", l)
    }
    function revert() {
        if (!previous) return
        var now = Api.settings["dashboard.tiles"] || null, back = previous.tiles
        Api.setSetting("dashboard.tiles_previous", { tiles: now }); Api.setSetting("dashboard.tiles", back)
        reverted = !reverted; changed = false
    }
    function removeAt(i) { var l = arrangement(); l.splice(i, 1); store(l) }
    function change(i, what) { var l = arrangement(); for (var k in what) l[i][k] = what[k]; store(l) }
    // ---- carrying a widget: hold it, it lifts, the others make room ----
    property Item carried: null
    property Item held: null               // a finger is on it, and may be about to pick it up
    property point from: Qt.point(0, 0)
    property point finger: Qt.point(0, 0)   // in the grid
    property point grip: Qt.point(0, 0)     // where on the widget
    function slides(item, x, y) {           // is there a slider or a dial under the finger?
        for (var c = item.childAt(x, y); c; c = item.childAt(x, y)) { if (c.sliding && c.enabled) return true; var q = c.mapFromItem(item, x, y); x = q.x; y = q.y; item = c }
        return false
    }
    function touch(slot, at) {
        var w = slot.widget; if (!w || carried || picker.opened) return
        if (editing) { var c = w.controls.mapFromItem(null, at.x, at.y); if (c.x >= 0 && c.y >= 0 && c.x < w.controls.width && c.y < w.controls.height) return }
        else { var q = w.mapFromItem(null, at.x, at.y); if (slides(w, q.x, q.y)) return }
        held = slot; from = Qt.point(at.x, at.y); hold.interval = editing ? 180 : 520; hold.restart()
    }
    function drag(slot, at) {
        if (carried === slot) { finger = dash.mapFromItem(null, at.x, at.y); scene = Qt.point(at.x, at.y); if (!settle.running) settle.start() }
        else if (held === slot && Math.abs(at.x - from.x) + Math.abs(at.y - from.y) > 14) { hold.stop(); held = null }
    }
    function let_go(slot) { if (held === slot) { hold.stop(); held = null } if (carried === slot) put() }
    property point scene: Qt.point(0, 0)
    Timer { id: hold; onTriggered: if (home.held) {
        var s = home.held; home.held = null; home.editing = true; home.scene = home.from
        home.grip = s.mapFromItem(null, home.from.x, home.from.y); home.finger = dash.mapFromItem(null, home.from.x, home.from.y); home.carried = s } }
    // The place nearest to where it's being held, trying every order
    Timer { id: settle; interval: 70; onTriggered: home.makeRoom() }
    function makeRoom() {
        if (!carried) return
        var all = arrangement(), me = carried.at, it = all.splice(me, 1)[0], x = finger.x - grip.x, y = finger.y - grip.y, best = -1, near = 1e9, now = 1e9
        for (var k = 0; k <= all.length; k++) {
            var l = all.slice(); l.splice(k, 0, it); var p = pack(l)[k], d = Math.abs(p.x * (colW + gap) - x) + Math.abs(p.y * (unit + gap) - y)
            if (k === me) now = d
            if (d < near - 1) { near = d; best = k }
        }
        if (best !== me && near < now - 24) { tiles.move(me, best, 1); changes++ }
    }
    function put() {
        if (!carried) return
        makeRoom(); settle.stop(); carried = null
        if (JSON.stringify(arrangement()) !== JSON.stringify(layout.map(function(w) { var o = { type: home.real(w.type), size: w.size }; if (w.look) o.look = w.look; return o }))) store(arrangement())
    }
    Timer { interval: 16; repeat: true; running: home.carried !== null      // near the top or the bottom, the page goes along
        onTriggered: { var y = flick.mapFromItem(null, 0, home.scene.y).y, d = y < 70 ? -9 : y > flick.height - 70 ? 9 : 0, to = Math.max(0, Math.min(flick.contentHeight - flick.height, flick.contentY + d))
                       if (d && to !== flick.contentY) { flick.contentY = to; home.finger = dash.mapFromItem(null, home.scene.x, home.scene.y); if (!settle.running) settle.start() } } }

    function addable() {
        var types = allTypes.map(function(t) { return { type: t, label: home.labels[t] || t.charAt(0).toUpperCase() + t.slice(1) } })
        Api.extensions.forEach(function(e) { if (e.enabled) e.widgets.forEach(function(w) { types.push({ type: w.type, label: w.title }) }) })
        changes; return types.filter(function(t) { return !home.arrangement().some(function(w) { return w.type === t.type }) })
    }
    // The arrows: on to the next place that is really somewhere else
    function move(i, dir) {
        var all = arrangement(), here = spots[i], it = all.splice(i, 1)[0]
        for (var k = i + dir; k >= 0 && k <= all.length; k += dir) {
            var l = all.slice(); l.splice(k, 0, it); var p = pack(l)[k]
            if (p.x !== here.x || p.y !== here.y) { store(l); return }
        }
    }
    function add(type) { var l = arrangement(); l.push({ type: type, size: type.indexOf("app:") === 0 ? "s" : ["foryou"].indexOf(type) >= 0 ? "t" : type === "lights" || type === "cameras" ? "l" : "m" }); store(l) }

    Wallpaper { anchors.fill: parent; wall: Theme.wallpaperNight !== "" && Sky.night ? Theme.wallpaperNight : Theme.wallpaper; dim: Theme.wallpaperDim; running: home.enabled && !Api.resting }

    StatusBar { id: bar; width: parent.width; editing: home.editing
                onBellClicked: home.openApp("cloak.notifications")
                onEditClicked: home.editing = !home.editing
                onMediaClicked: home.openApp("cloak.media"); onAppsClicked: home.openLauncher(); onWeatherClicked: home.openApp("cloak.weather"); onSettingsClicked: home.openApp("cloak.settings") }

    Flickable {
        id: flick
        interactive: !home.carried
        anchors.top: bar.bottom; anchors.bottom: Theme.sideBar ? parent.bottom : dock.top
        anchors.left: Theme.sideBar ? rail.right : parent.left; anchors.right: parent.right
        anchors.leftMargin: Theme.sideBar ? Theme.s4 : Theme.s5; anchors.rightMargin: Theme.s5
        anchors.bottomMargin: Theme.sideBar ? (home.editing ? 80 + Theme.s3 * 2 : 0) : Theme.s3
        contentHeight: dash.height + Theme.s4 + (home.editing ? adder.height + Theme.s5 * 2 : 0)
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        // Long-press (touch) or right-click (mouse) on empty space edits the home screen
        MouseArea { width: parent.width; height: Math.max(parent.height, dash.height); acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onPressAndHold: home.editing = true; onClicked: (m) => { if (m.button === Qt.RightButton) home.editing = true } }
        Item {
            id: dash
            width: parent.width
            height: home.gridRows * (home.unit + home.gap) - home.gap
            Repeater {
                model: tiles
                Item {
                    id: slot
                    readonly property int at: index
                    readonly property var spot: home.spots[index] || { x: 0, y: 0, w: 1, h: 3 }
                    readonly property bool lifted: home.carried === slot
                    readonly property alias widget: tile.widget
                    x: lifted ? home.finger.x - home.grip.x : spot.x * (home.colW + home.gap)
                    y: lifted ? home.finger.y - home.grip.y : spot.y * (home.unit + home.gap)
                    width: home.wide(spot.w); height: home.high(spot.h)
                    z: lifted ? 20 : landing.running ? 10 : 0
                    scale: lifted ? 1.05 : 1
                    onLiftedChanged: if (!lifted) landing.restart()
                    Timer { id: landing; interval: 300 }
                    Behavior on x { enabled: home.editing && !slot.lifted; NumberAnimation { duration: Theme.panel; easing.type: Easing.OutCubic } }
                    Behavior on y { enabled: home.editing && !slot.lifted; NumberAnimation { duration: Theme.panel; easing.type: Easing.OutCubic } }
                    Behavior on scale { NumberAnimation { duration: Theme.quick; easing.type: Easing.OutCubic } }
                    Repeater { model: slot.lifted ? 4 : 0
                        Rectangle { anchors.fill: parent; anchors.margins: -5 * (index + 1); anchors.topMargin: 6 - 3 * index; anchors.bottomMargin: -12 - 5 * index; radius: Theme.radiusCard + 5 * (index + 1); color: "#000000"; opacity: 0.13 } }
                    Tile {
                        id: tile
                        anchors.fill: parent
                        home: home_; type: model.type; look: model.look
                        editing: home.editing; lifted: slot.lifted
                        enabled: !slot.lifted
                        onEdit: home.editing = true
                        onRemove: home.removeAt(slot.at)
                        onResize: picker.show(slot.at)
                        onShift: (dir) => home.move(slot.at, dir)
                    }
                    Item {      // above the widget: it only watches, so taps still reach what's under it
                        anchors.fill: parent
                        PointHandler {
                            acceptedButtons: Qt.LeftButton
                            onActiveChanged: active ? home.touch(slot, point.scenePosition) : home.let_go(slot)
                            onPointChanged: if (active) home.drag(slot, point.scenePosition)
                        }
                    }
                }
            }
        }
        Column {
            id: adder
            visible: home.editing
            anchors.top: dash.bottom; anchors.topMargin: Theme.s5
            width: parent.width
            spacing: Theme.s3
          Flow {
            width: parent.width
            spacing: Theme.s3
            Repeater {
                model: home.addable()
                CButton { text: "+ " + modelData.label; onClicked: home.add(modelData.type) }
            }
          }
          CText { visible: home.appsToAdd().length > 0; text: "Apps"; secondary: true; font.weight: Font.Medium; topPadding: Theme.s2 }
          Flow {
            width: parent.width
            spacing: Theme.s3
            Repeater {
                model: home.appsToAdd()
                CButton { text: "+ " + modelData.name; onClicked: home.add("app:" + modelData.id) }
            }
          }
        }
    }

    // Dock
    Rectangle {
        id: dock
        visible: !Theme.sideBar
        opacity: home.editing ? 0 : 1; enabled: !home.editing
        anchors.bottom: parent.bottom; anchors.bottomMargin: Theme.s3
        anchors.horizontalCenter: parent.horizontalCenter
        width: dockRow.width + Theme.s4 * 2; height: 80
        radius: Theme.buttonShape === "square" ? Theme.radiusControl : 36
        color: Theme.cardColor
        border.width: Theme.hardShadow ? 2 : Theme.borderWidth; border.color: Theme.borderColor
        Row {
            id: dockRow
            anchors.centerIn: parent
            spacing: Theme.s3
            Repeater {
                model: [ { id: "launcher", icon: "apps" }, { id: "cloak.home", icon: "home" }, { id: "cloak.live", icon: "radar" }, { id: "cloak.media", icon: "music" }, { id: "cloak.calendar", icon: "calendar" },
                         { id: "cloak.tasks", icon: "tasks" }, { id: "cloak.notes", icon: "notes" },
                         { id: "cloak.timers", icon: "timer" }, { id: "cloak.settings", icon: "settings" } ]
                AppIcon { appId: modelData.id; size: 52; official: false
                    MouseArea { anchors.fill: parent
                        onClicked: modelData.id === "launcher" ? home.openLauncher() : home.openApp(modelData.id) } }
            }
            Rectangle { width: 1; height: 32; color: Theme.divider; anchors.verticalCenter: parent.verticalCenter }
            Rectangle {
                width: askRow.width + Theme.s5 * 2; height: 56; radius: Theme.buttonShape === "square" ? Theme.radiusControl : 28
                color: askArea.pressed ? Qt.darker(Theme.accent, 1.15) : Theme.accent
                Row { id: askRow; anchors.centerIn: parent; spacing: Theme.s2
                    Icon { name: "assistant"; onAccent: true; size: 20; anchors.verticalCenter: parent.verticalCenter }
                    CText { text: "Ask CLOAK"; color: Theme.textOnAccent; font.weight: Font.Medium; anchors.verticalCenter: parent.verticalCenter } }
                MouseArea { id: askArea; anchors.fill: parent; onClicked: home.openAssistant() }
            }
        }
    }

    // The same apps down the side (Settings › Appearance › Apps)
    Rectangle {
        id: rail
        visible: Theme.sideBar
        x: Theme.s4; anchors.verticalCenter: parent.verticalCenter; anchors.verticalCenterOffset: 26
        width: Theme.sideBar ? 76 : 0; height: Math.min(home.height - bar.height - Theme.s4 * 2, railCol.height + Theme.s3 * 2)
        radius: Theme.buttonShape === "square" ? Theme.radiusControl : Math.max(Theme.radiusCard, 26); color: Theme.cardColor
        border.width: Theme.hardShadow ? 2 : Theme.borderWidth; border.color: Theme.borderColor
        Flickable { anchors.fill: parent; anchors.margins: Theme.s3; contentHeight: railCol.height; clip: true; boundsBehavior: Flickable.StopAtBounds
            Column { id: railCol; width: parent.width; spacing: Theme.s3
                Repeater { model: Theme.sideBar ? ["cloak.home", "cloak.live", "cloak.calendar", "cloak.tasks", "cloak.media", "cloak.notes", "cloak.timers", "cloak.settings"] : []
                    AppIcon { appId: modelData; size: 52; MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: home.openApp(modelData) } } }
                Rectangle { width: 52; height: 52; radius: 26; color: Theme.accent; Icon { anchors.centerIn: parent; name: "assistant"; onAccent: true }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: home.openAssistant() } } } }
    }

    // While editing: what to do with the changes
    Rectangle {
        visible: home.editing
        anchors.bottom: parent.bottom; anchors.bottomMargin: Theme.s3; anchors.horizontalCenter: parent.horizontalCenter
        width: tools.width + Theme.s4 * 2; height: 80; radius: dock.radius
        color: Theme.raised; border.width: Theme.hardShadow ? 2 : 1; border.color: Theme.divider
        MouseArea { anchors.fill: parent }
        Row { id: tools; anchors.centerIn: parent; spacing: Theme.s3
            CButton { text: "Done"; kind: "primary"; onClicked: home.editing = false }
            CButton { text: home.reverted ? "Undo revert" : "Revert to previous"; visible: home.previous !== null
                      enabled: home.previous !== null && JSON.stringify(home.previous.tiles) !== JSON.stringify(Api.settings["dashboard.tiles"] || null); onClicked: home.revert() }
            CButton { text: "Add widgets"; onClicked: flick.contentY = Math.max(0, Math.min(dash.height, flick.contentHeight - flick.height)) }
            CButton { text: "Ready-made layout"; kind: "quiet"; onClicked: home.store(null) }
            CText { visible: home.width > 1100; text: "Hold a widget to move it"; secondary: true; anchors.verticalCenter: parent.verticalCenter } }
    }
    LookPicker { id: picker; home: home_ }
}
