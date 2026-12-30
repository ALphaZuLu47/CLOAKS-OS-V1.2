import QtQuick
import "../design"
import "../client"

// CLOAK HOME: status bar, a grid of cards, and the apps along the bottom or down the side.
Item {
    id: home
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
    readonly property var spots: {
        if (!home) return []
        var full = [], out = []
        function free(x, y, w, h) { for (var j = y; j < y + h; j++) for (var i = x; i < x + w; i++) if (full[j * 8 + i]) return false; return true }
        layout.forEach(function(it) {
            var w = home.span(it.size), h = home.rows(it), y = 0, x = 0, found = false
            for (y = 0; !found; y++) for (x = 0; x + w <= home.cols; x++) if (free(x, y, w, h)) { found = true; break }
            y -= 1
            for (var j = y; j < y + h; j++) for (var i = x; i < x + w; i++) full[j * 8 + i] = true
            out.push({ x: x, y: y, w: w, h: h })
        })
        return out
    }
    readonly property int gridRows: spots.reduce(function(a, s) { return Math.max(a, s.y + s.h) }, 0)

    // Every installed app, so any of them can have a widget ("app:<id>")
    property var apps: []
    function loadApps() { Api.get("/apps", function(ok, d) { if (ok && home) home.apps = d.cloak.concat(d.desktop) }) }
    function appInfo(id) { return apps.filter(function(a) { return a.id === id })[0] || null }
    function openFor(type) {
        if (type.indexOf("app:") !== 0) return appFor[type] || ""
        var a = appInfo(type.slice(4))
        return !a ? "" : a.kind === "desktop" ? "desktop:" + a.id : a.id
    }
    function appsToAdd() { return apps.filter(function(a) { return !home.layout.some(function(w) { return w.type === "app:" + a.id }) }) }
    Component.onCompleted: loadApps()
    onEditingChanged: if (editing) loadApps()
    Connections { target: Api; function onEvent(topic) { if (topic === "apps.changed") home.loadApps() } }

    function save(l) { Api.setSetting("dashboard.tiles", l) }
    function removeAt(i) { var l = layout.slice(); l.splice(i, 1); save(l) }
    function resizeAt(i) {
        var order = ["s", "m", "t", "l", "x", "w"], l = JSON.parse(JSON.stringify(layout))
        l[i].size = order[(order.indexOf(l[i].size) + 1) % order.length]; save(l)
    }
    function addable() {
        var types = allTypes.map(function(t) { return { type: t, label: home.labels[t] || t.charAt(0).toUpperCase() + t.slice(1) } })
        Api.extensions.forEach(function(e) { if (e.enabled) e.widgets.forEach(function(w) { types.push({ type: w.type, label: w.title }) }) })
        return types.filter(function(t) { return !home.layout.some(function(w) { return w.type === t.type }) })
    }
    function move(i, dir) {
        var j = i + dir, l = layout.slice()
        if (j < 0 || j >= l.length) return
        var t = l[i]; l[i] = l[j]; l[j] = t; save(l)
    }
    function add(type) { var l = layout.slice(); l.push({ type: type, size: type.indexOf("app:") === 0 ? "s" : ["foryou"].indexOf(type) >= 0 ? "t" : type === "lights" || type === "cameras" ? "l" : "m" }); save(l) }

    Wallpaper { anchors.fill: parent; wall: Theme.wallpaperNight !== "" && Sky.night ? Theme.wallpaperNight : Theme.wallpaper; dim: Theme.wallpaperDim; running: home.enabled && !Api.resting }

    StatusBar { id: bar; width: parent.width; editing: home.editing
                onBellClicked: home.openApp("cloak.notifications")
                onEditClicked: home.editing = !home.editing
                onMediaClicked: home.openApp("cloak.media"); onAppsClicked: home.openLauncher(); onWeatherClicked: home.openApp("cloak.weather"); onSettingsClicked: home.openApp("cloak.settings") }

    Flickable {
        anchors.top: bar.bottom; anchors.bottom: Theme.sideBar ? parent.bottom : dock.top
        anchors.left: Theme.sideBar ? rail.right : parent.left; anchors.right: parent.right
        anchors.leftMargin: Theme.sideBar ? Theme.s4 : Theme.s5; anchors.rightMargin: Theme.s5
        anchors.bottomMargin: Theme.sideBar ? 0 : Theme.s3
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
                model: home.layout
                Loader {
                    id: slot
                    property var spec: modelData
                    property int idx: index
                    readonly property var spot: home.spots[index] || { x: 0, y: 0, w: 1, h: 3 }
                    x: spot.x * (home.colW + home.gap); y: spot.y * (home.unit + home.gap)
                    width: spot.w * (home.colW + home.gap) - home.gap; height: spot.h * (home.unit + home.gap) - home.gap
                    source: spec.type.indexOf("app:") === 0 ? "AppWidget.qml" : spec.type.indexOf("ext:") === 0 ? "ExtensionWidget.qml" : ({ clock: "ClockWidget.qml", weather: "WeatherWidget.qml", calendar: "CalendarWidget.qml",
                               tasks: "TasksWidget.qml", notes: "NotesWidget.qml", timers: "TimersWidget.qml",
                               notifications: "NotificationsWidget.qml", nowplaying: "NowPlayingWidget.qml",
                               media: "MediaWidget.qml", podcasts: "PodcastsWidget.qml", home: "SmartHomeWidget.qml",
                               live: "LiveHomeWidget.qml", foryou: "ForYouWidget.qml", lights: "LightsWidget.qml", climate: "ClimateWidget.qml", cameras: "CamerasWidget.qml" })[spec.type] || "PlaceholderWidget.qml"
                    onLoaded: {
                        if (spec.type.indexOf("ext:") === 0) item.type = spec.type
                        if (spec.type.indexOf("app:") === 0) {
                            item.appId = spec.type.slice(4)
                            item.app = Qt.binding(function() { return home.appInfo(slot.spec.type.slice(4)) })
                        }
                        item.editing = Qt.binding(function() { return home.editing })
                        item.clickable = Qt.binding(function() { return !home.editing && home.openFor(slot.spec.type) !== "" })
                        if (source.toString().indexOf("Placeholder") >= 0)
                            item.title = ({ media: "Media", home: "Smart home" })[spec.type] || spec.type
                        item.clicked.connect(function() { home.openApp(home.openFor(slot.spec.type)) })
                        item.held.connect(function() { home.editing = true })
                        item.removeRequested.connect(function() { home.removeAt(slot.idx) })
                        item.resizeRequested.connect(function() { home.resizeAt(slot.idx) })
                        item.moveRequested.connect(function(dir) { home.move(slot.idx, dir) })
                        if (item.openApp !== undefined) item.openApp.connect(function(id) { home.openApp(id) })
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
            CButton { text: "Done"; kind: "primary"; onClicked: home.editing = false }
            CButton { text: "Reset layout"; kind: "quiet"; onClicked: home.save(null) }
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
}
