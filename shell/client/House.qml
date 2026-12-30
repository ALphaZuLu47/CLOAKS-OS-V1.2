pragma Singleton
import QtQuick

// What Live Home knows, for the widgets: mode, people, cameras, things to check, and the floor plan.
QtObject {
    id: h
    property var now: null                // GET /live
    property var plan: null               // GET /live/plan: floors with walls and rooms, or null without a house file
    property string rev: ""
    property int watchers: 0              // widgets on screen; nothing is asked for without one
    function load() { Api.get("/live", function(ok, d) { if (!ok) return; h.now = d; if (d.rev !== h.rev) { h.rev = d.rev || ""; if (d.rev) Api.get("/live/plan", function(ok2, p) { h.plan = ok2 ? p : null }); else h.plan = null } }) }
    function setMode(m) { Api.post("/live/mode", { mode: m }, function(ok) { h.load() }) }
    onWatchersChanged: if (watchers > 0 && !poll.running) load()
    property Timer poll: Timer { interval: 4000; repeat: true; running: h.watchers > 0 && Api.token !== ""; triggeredOnStart: true; onTriggered: h.load() }
    property Connections ev: Connections { target: Api; function onEvent(topic) { if (h.watchers > 0 && topic.indexOf("live.") === 0) h.load() } }
}
