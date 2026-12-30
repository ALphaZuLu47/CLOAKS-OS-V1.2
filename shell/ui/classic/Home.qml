import QtQuick
import ".." as Up
import "../../design"
import "../../client"

// CLOAK HOME: status bar, customisable dashboard, dock.
Item {
    id: home
    signal openApp(string id)
    signal openLauncher()
    signal openAssistant()
    property bool editing: false
    readonly property var layout: Api.settings["dashboard.layout"] || []
    // a screen standing up (portrait) gets two columns at most, so widgets stay readable
    readonly property int cols: home.height > home.width ? Math.min(2, Theme.columns) : Theme.columns
    readonly property int gap: Theme.s5
    readonly property real colW: (dash.width - gap * (cols - 1)) / cols

    readonly property var appFor: ({ weather: "cloak.weather", calendar: "cloak.calendar", tasks: "cloak.tasks",
                                     notes: "cloak.notes", timers: "cloak.timers", notifications: "cloak.notifications", clock: "cloak.timers",
                                     nowplaying: "cloak.media", media: "", podcasts: "cloak.podcasts", home: "cloak.home" })
    readonly property var allTypes: ["clock", "weather", "calendar", "tasks", "notes", "timers", "notifications", "nowplaying", "media", "podcasts", "home"]
    readonly property var labels: ({ nowplaying: "Now playing", media: "Media shortcuts", home: "Smart home" })
    readonly property var defaultLayout: [{ type: "clock", size: "w" }, { type: "home", size: "l" }, { type: "weather", size: "m" }, { type: "calendar", size: "m" },
        { type: "tasks", size: "m" }, { type: "notes", size: "m" }, { type: "timers", size: "s" }, { type: "notifications", size: "s" }]

    // Every installed app, so any of them can have a widget ("app:<id>")
    property var apps: []
    function loadApps() { Api.get("/apps", function(ok, d) { if (ok) home.apps = d.cloak.concat(d.desktop) }) }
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

    function save(l) { Api.setSetting("dashboard.layout", l) }
    function removeAt(i) { var l = layout.slice(); l.splice(i, 1); save(l) }
    function resizeAt(i) {
        var order = ["s", "m", "l", "w"], l = JSON.parse(JSON.stringify(layout))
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
    function add(type) { var l = layout.slice(); l.push({ type: type, size: type.indexOf("app:") === 0 ? "s" : "m" }); save(l) }

    // Wallpaper: a preset gradient or an imported photo, darkened for readable text
    Rectangle {
        anchors.fill: parent
        visible: Theme.wallpaperStops.length > 0
        gradient: Gradient {
            orientation: Gradient.Vertical
            GradientStop { position: 0.0; color: Theme.wallpaperStops[0] || "black" }
            GradientStop { position: 0.55; color: Theme.wallpaperStops[1] || Theme.wallpaperStops[0] || "black" }
            GradientStop { position: 1.0; color: Theme.wallpaperStops[Theme.wallpaperStops.length - 1] || "black" }
        }
    }
    Image {
        anchors.fill: parent
        visible: Theme.wallpaper.indexOf("photo:") === 0
        source: visible ? Api.wallpaperUrl(Theme.wallpaper) : ""
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
    }
    Rectangle { anchors.fill: parent; color: "black"; opacity: Theme.walled ? Theme.wallpaperDim : 0 }

    StatusBar { id: bar; width: parent.width; editing: home.editing
                onBellClicked: home.openApp("cloak.notifications")
                onEditClicked: home.editing = !home.editing
                onMediaClicked: home.openApp("cloak.media") }

    Flickable {
        anchors.top: bar.bottom; anchors.bottom: dock.top
        anchors.left: parent.left; anchors.right: parent.right
        anchors.leftMargin: Theme.s6; anchors.rightMargin: Theme.s6
        anchors.topMargin: Theme.s2; anchors.bottomMargin: Theme.s4
        contentHeight: dash.height + (home.editing ? adder.height + Theme.s5 * 2 : 0)
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        // Long-press (touch) or right-click (mouse) on empty space edits the home screen
        MouseArea { width: parent.width; height: Math.max(parent.height, dash.height); acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onPressAndHold: home.editing = true; onClicked: (m) => { if (m.button === Qt.RightButton) home.editing = true } }
        Flow {
            id: dash
            width: parent.width
            spacing: home.gap
            Repeater {
                model: home.layout
                Loader {
                    id: slot
                    property var spec: modelData
                    property int idx: index
                    width: spec.size === "w" ? dash.width : spec.size === "l" ? home.colW * 2 + home.gap : home.colW
                    height: spec.type === "clock" ? 152 : spec.size === "s" ? 152 : 200
                    source: spec.type.indexOf("app:") === 0 ? "AppWidget.qml" : spec.type.indexOf("ext:") === 0 ? "ExtensionWidget.qml" : ({ clock: "ClockWidget.qml", weather: "WeatherWidget.qml", calendar: "CalendarWidget.qml",
                               tasks: "TasksWidget.qml", notes: "NotesWidget.qml", timers: "TimersWidget.qml",
                               notifications: "NotificationsWidget.qml", nowplaying: "NowPlayingWidget.qml",
                               media: "MediaWidget.qml", podcasts: "PodcastsWidget.qml", home: "SmartHomeWidget.qml" })[spec.type] || "PlaceholderWidget.qml"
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
                        if (spec.type === "media") item.openApp.connect(function(id) { home.openApp(id) })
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
            CButton { text: "Reset layout"; kind: "quiet"; onClicked: home.save(home.defaultLayout) }
            Repeater {
                model: home.addable()
                CButton { text: "+ " + modelData.label; onClicked: home.add(modelData.type) }
            }
          }
          CText { visible: home.appsToAdd().length > 0; text: "APP WIDGETS"; role: "small"; secondary: true; font.letterSpacing: 1.2; topPadding: Theme.s2 }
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
        anchors.bottom: parent.bottom; anchors.bottomMargin: Theme.s4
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
                model: [ { id: "launcher", icon: "apps" }, { id: "cloak.home", icon: "home" }, { id: "cloak.media", icon: "music" }, { id: "cloak.calendar", icon: "calendar" },
                         { id: "cloak.tasks", icon: "tasks" }, { id: "cloak.notes", icon: "notes" },
                         { id: "cloak.timers", icon: "timer" }, { id: "cloak.settings", icon: "settings" } ]
                Up.AppIcon { appId: modelData.id; size: 52; official: false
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
}
