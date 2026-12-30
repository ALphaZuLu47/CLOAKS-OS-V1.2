import QtQuick
import QtQuick.Window
import "../design"
import "../client"

// The picture behind the home screen or the resting clock: a colour blend, a photo, the CLOAK logo,
// or one of the live ones. Live wallpapers move only while they are on screen.
Item {
    id: w
    property string wall: "none"
    property real dim: 0.25
    property bool running: visible
    // Nothing moves behind another app's window, or on a PC that draws everything with its processor
    readonly property bool lively: running && !Theme.reduceMotion && (!w.Window.window || w.Window.window.active) && w.GraphicsInfo.api !== GraphicsInfo.Software
    property color blank: "transparent"
    readonly property var preset: Api.looks ? Api.looks.wallpapers.filter(function(x) { return x.id === w.wall })[0] || null : null
    readonly property var stops: preset && preset.stops ? preset.stops : []
    readonly property bool photo: wall.indexOf("photo:") === 0
    clip: true
    Rectangle { anchors.fill: parent; color: w.blank }
    Rectangle {
        anchors.fill: parent; visible: w.stops.length > 0
        gradient: Gradient {
            GradientStop { position: 0.0; color: w.stops[0] || "black" }
            GradientStop { position: 0.55; color: w.stops[1] || w.stops[0] || "black" }
            GradientStop { position: 1.0; color: w.stops[w.stops.length - 1] || "black" }
        }
    }
    // A new photo fades in over the old one
    Image { id: back; anchors.fill: parent; fillMode: Image.PreserveAspectCrop; visible: w.photo; asynchronous: true }
    Image {
        id: front
        anchors.fill: parent; fillMode: Image.PreserveAspectCrop; asynchronous: true; visible: w.photo
        source: w.photo ? Api.wallpaperUrl(w.wall) : ""
        opacity: status === Image.Ready ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.reduceMotion ? 0 : 500; onRunningChanged: if (!running && front.opacity === 1) back.source = front.source } }
        // Gentle motion: the photo drifts slowly, like a film
        readonly property bool drift: Api.settings["appearance.wallpaper_motion"] === true && w.lively && w.photo
        transformOrigin: Item.Center
        SequentialAnimation on scale { running: front.drift; loops: Animation.Infinite; alwaysRunToEnd: false
            NumberAnimation { from: 1.0; to: 1.09; duration: 50000; easing.type: Easing.InOutSine } NumberAnimation { from: 1.09; to: 1.0; duration: 50000; easing.type: Easing.InOutSine } }
    }
    Loader {
        id: live
        anchors.fill: parent
        active: !!w.preset && !!w.preset.live
        source: active ? "walls/" + w.preset.live + ".qml" : ""
        onLoaded: { item.moving = Qt.binding(function() { return w.lively }); if (item.variant !== undefined) item.variant = Qt.binding(function() { return w.preset ? w.preset.variant || "" : "" }) }
    }
    Rectangle { anchors.fill: parent; color: "black"; opacity: w.wall === "none" ? 0 : w.dim }
}
