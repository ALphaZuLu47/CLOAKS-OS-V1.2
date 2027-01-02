pragma Singleton
import QtQuick

// What Live Home knows, for the widgets: mode, people, cameras, things to check, and the floor plan.
QtObject {
    id: h
    property var now: null                // GET /live
    property var plan: null               // GET /live/plan: floors with walls and rooms, or null without a house file
    property string rev: ""
    property var picture: null            // GET /live/picture: the stills for the 3D widget (services/cloak/home/picture.py)
    property int beat: 0
    property int watchers: 0              // widgets on screen; nothing is asked for without one
    function load() { Api.get("/live", function(ok, d) { if (!ok) return; h.now = d; if (d.rev !== h.rev) { h.rev = d.rev || ""; if (d.rev) Api.get("/live/plan", function(ok2, p) { h.plan = ok2 ? p : null }); else h.plan = null } }) }
    function loadPicture() { Api.get("/live/picture", function(ok, d) { var p = ok && d.ready ? d : null; if (JSON.stringify(p) !== JSON.stringify(h.picture)) h.picture = p }) }
    function still(name, colour) { return Api.base + "/live/picture/" + name + "?k=" + picture.key + (colour ? "&c=" + colour : "") + "&token=" + encodeURIComponent(Api.token) }
    // a place on the floor (feet), or h="head" above it, as a place in the picture (0 to 1)
    function spot(x, y, h) { var m = h === "head" ? picture.head : picture.ground, w = m[6] * x + m[7] * y + m[8]; return Qt.point((m[0] * x + m[1] * y + m[2]) / w, (m[3] * x + m[4] * y + m[5]) / w) }
    function setMode(m) { Api.post("/live/mode", { mode: m }, function(ok) { h.load() }) }
    onWatchersChanged: if (watchers > 0 && !poll.running) load()
    property Timer poll: Timer { interval: h.picture && h.now && h.now.people.length && !Api.resting ? 1000 : 4000; repeat: true; running: h.watchers > 0 && Api.token !== ""; triggeredOnStart: true
        onTriggered: { h.load(); if (h.now && h.now.rev && h.beat++ % (h.picture && h.picture.current ? 15 : 3) === 0) h.loadPicture() } }
    property Connections ev: Connections { target: Api; function onEvent(topic) { if (h.watchers > 0 && topic.indexOf("live.") === 0) { h.load(); if (topic === "live.picture" || topic === "live.house") h.loadPicture() } } }
}
