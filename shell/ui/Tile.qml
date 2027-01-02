import QtQuick
import "../design"
import "../client"

// One widget, whichever it is: on the home screen, or as a small preview in the size and look picker.
Item {
    id: t
    property Item home: null
    property string type: ""
    property string look: ""
    property bool editing: false
    property bool lifted: false
    property bool preview: false
    readonly property alias widget: box.item
    signal edit()
    signal remove()
    signal resize()
    signal shift(int dir)
    Loader {
        id: box
        anchors.fill: parent
        source: t.type === "" ? "" : t.type.indexOf("app:") === 0 ? "AppWidget.qml" : t.type.indexOf("ext:") === 0 ? "ExtensionWidget.qml" : ({ clock: "ClockWidget.qml", weather: "WeatherWidget.qml", calendar: "CalendarWidget.qml",
                   tasks: "TasksWidget.qml", notes: "NotesWidget.qml", timers: "TimersWidget.qml",
                   notifications: "NotificationsWidget.qml", nowplaying: "NowPlayingWidget.qml",
                   media: "MediaWidget.qml", podcasts: "PodcastsWidget.qml", home: "SmartHomeWidget.qml",
                   live: "LiveHomeWidget.qml", foryou: "ForYouWidget.qml", lights: "LightsWidget.qml", climate: "ClimateWidget.qml", cameras: "CamerasWidget.qml" })[t.type] || "PlaceholderWidget.qml"
        onLoaded: {
            if (t.type.indexOf("ext:") === 0) item.type = t.type
            if (t.type.indexOf("app:") === 0) { item.appId = t.type.slice(4); item.app = Qt.binding(function() { return t.home.appInfo(t.type.slice(4)) }) }
            if (source.toString().indexOf("Placeholder") >= 0) item.title = ({ media: "Media", home: "Smart home" })[t.type] || t.type
            item.look = Qt.binding(function() { return t.look })
            if (t.preview) return
            item.editing = Qt.binding(function() { return t.editing })
            item.lifted = Qt.binding(function() { return t.lifted })
            item.clickable = Qt.binding(function() { return !t.editing && t.home.openFor(t.type) !== "" })
            item.clicked.connect(function() { t.home.openApp(t.home.openFor(t.type)) })
            item.held.connect(function() { t.edit() })
            item.removeRequested.connect(function() { t.remove() })
            item.resizeRequested.connect(function() { t.resize() })
            item.moveRequested.connect(function(dir) { t.shift(dir) })
            if (item.openApp !== undefined) item.openApp.connect(function(id) { t.home.openApp(id) })
        }
    }
}
