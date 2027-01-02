pragma Singleton
import QtQuick

// What's playing on the device (CLOAK podcasts, or Spotify/Apple Music/YouTube in
// Chrome via MPRIS), refreshed every 2 seconds, plus the controls for it.
QtObject {
    id: m
    property var current: null       // {title, artist, playing, position, length, player, source, app, name, art}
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
        return current.name || (current.source === "browser" ? "Chrome" : current.player)
    }
    // The cover, as an address a picture can load ("" if the player has none)
    readonly property string art: !current || !current.art ? "" : current.art.indexOf("https://") === 0 ? current.art : Api.base + current.art + "?token=" + encodeURIComponent(Api.token)
    // The app it's coming from, to open when someone taps what's playing
    readonly property string app: !current ? "" : current.source === "podcasts" || current.player === "cloak" ? "cloak.podcasts" : current.app || ""
    property Timer poll: Timer { interval: 2000; repeat: true; running: Api.token !== ""; triggeredOnStart: true; onTriggered: m.refresh() }
    property Connections ev: Connections { target: Api; function onEvent(topic) { if (topic.indexOf("media.") === 0) m.refresh() } }
}
