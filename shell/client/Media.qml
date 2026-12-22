pragma Singleton
import QtQuick

// What's playing on the device (CLOAK podcasts, or Spotify/Apple Music/YouTube in
// Chrome via MPRIS), refreshed every 2 seconds, plus the controls for it.
QtObject {
    id: m
    property var current: null       // {title, artist, playing, position, length, player, source}
    property var apps: []             // web apps with ready/note
    readonly property bool playing: current !== null && current.playing === true

    function refresh() { Api.get("/media/now", function(ok, d) { if (ok) m.current = d.current }) }
    function control(action) {
        Api.post("/media/control", { action: action, player: current ? current.player : null }, function(ok, d) {
            if (!ok) console.warn("media control:", d.detail); m.refresh() })
    }
    function loadApps() { Api.get("/media/apps", function(ok, d) { if (ok) m.apps = d.apps }) }
    function sourceName() {
        if (!current) return ""
        if (current.source === "podcasts" || current.player === "cloak") return "Podcasts"
        if (current.source === "browser") return "Chrome"
        return current.player
    }
    property Timer poll: Timer { interval: 2000; repeat: true; running: Api.token !== ""; triggeredOnStart: true; onTriggered: m.refresh() }
    property Connections ev: Connections { target: Api; function onEvent(topic) { if (topic.indexOf("media.") === 0) m.refresh() } }
}
