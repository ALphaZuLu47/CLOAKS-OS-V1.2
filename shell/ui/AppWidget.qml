import QtQuick
import "../design"
import "../client"

// A widget for any installed app (type "app:<id>"): its icon and name; tap to open it. While a music or video app
// is playing, its widget shows what, with the controls.
WidgetFrame {
    id: w
    property string appId: ""
    property var app: null            // from Home.appInfo(); null until the list has loaded, or if it was removed
    property bool small: height < 170
    property string line: ""
    // Home Assistant runs on this device, so say whether it's up
    Timer { interval: 15000; running: w.appId === "home-assistant" && w.visible; repeat: true; triggeredOnStart: true
        onTriggered: { var x = new XMLHttpRequest()
            x.onreadystatechange = function() { if (x.readyState === XMLHttpRequest.DONE) w.line = x.status > 0 ? "Running" : "Starting…" }
            x.open("GET", "http://127.0.0.1:8123/manifest.json"); x.send() } }
    readonly property var playing: w.appId !== "" && Media.app === w.appId ? Media.current : null
    Row {
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width; spacing: Theme.s4
        AppIcon { id: ico; size: w.small ? 64 : 84; appId: w.appId; label: w.app ? w.app.name : ""
                  official: w.app ? w.app.kind !== "cloak" : true; anchors.verticalCenter: parent.verticalCenter }
        Column { width: parent.width - ico.width - Theme.s4; anchors.verticalCenter: parent.verticalCenter; spacing: 2
            CText { text: w.playing ? w.playing.title : w.app ? w.app.name : "App"; role: "heading"; width: parent.width; elide: Text.ElideRight }
            CText { text: w.playing ? w.playing.artist || w.app.name : !w.app ? "Not installed any more" : w.line || (w.app.kind === "desktop" ? "Opens in Desktop mode" : "Tap to open")
                    role: "small"; secondary: true; width: parent.width; elide: Text.ElideRight }
            MediaControls { visible: w.playing !== null; buttonSize: w.small ? 38 : 46; enabled: !w.editing } }
    }
}
