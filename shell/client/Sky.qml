pragma Singleton
import QtQuick

// The weather once for every screen, and the colours of the sky that go with it.
QtObject {
    id: k
    property var now: null                 // the /weather answer, or null
    property string error: ""
    property real minute: 0                // minutes since midnight, ticks once a minute
    function load() { Api.get("/weather", function(ok, d) { if (ok) { k.now = d; k.error = "" } else { k.error = d.detail; if (!k.now) k.now = null } }) }
    property Timer tick: Timer { interval: 60000; running: true; repeat: true; triggeredOnStart: true; onTriggered: { var d = new Date(); k.minute = d.getHours() * 60 + d.getMinutes() } }
    property Timer poll: Timer { interval: 600000; running: Api.token !== ""; repeat: true; triggeredOnStart: true; onTriggered: k.load() }
    property Connections ev: Connections { target: Api
        function onEvent(topic, data) { if (topic === "system.setting.changed" && (data.key.indexOf("weather") === 0 || data.key === "locale.units")) k.load() } }

    function at(iso, fallback) { var m = /T(\d+):(\d+)/.exec(iso || ""); return m ? Number(m[1]) * 60 + Number(m[2]) : fallback }
    readonly property real up: at(now && now.daily.length ? now.daily[0].sunrise : "", 400)
    readonly property real down: at(now && now.daily.length ? now.daily[0].sunset : "", 1120)
    // 1 in full daylight, 0 at night
    readonly property real day: Math.max(0, Math.min(1, (minute - up + 30) / 70)) * Math.max(0, Math.min(1, (down + 30 - minute) / 70))
    readonly property real golden: Math.max(0, 1 - Math.min(Math.abs(minute - up - 10), Math.abs(minute - down + 10)) / 70)
    readonly property string kind: now ? now.current.icon : "clear"
    readonly property bool night: day < 0.35
    function mixed(a, b, t) { a = Qt.color(a); b = Qt.color(b); return Qt.rgba(a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t, a.b + (b.b - a.b) * t, 1) }
    function shades(kind) {                // [day top, day bottom, night top, night bottom]
        return kind === "clear" ? ["#2E7BD6", "#7DBBF0", "#0B1433", "#2A3568"] : kind === "partly" ? ["#3C78B8", "#8FB6D8", "#101A38", "#33405F"]
             : kind === "rain" || kind === "drizzle" ? ["#3B566F", "#7290A5", "#0F1A26", "#2B3D4D"] : kind === "storm" ? ["#33375A", "#6A6590", "#10112A", "#34305A"]
             : kind === "snow" || kind === "sleet" ? ["#6A8FB5", "#B4CBDF", "#1A2740", "#4C6079"] : ["#566B80", "#93A5B4", "#151C26", "#38434F"]
    }
    readonly property var colors: { var s = shades(kind), top = mixed(s[2], s[0], day), low = mixed(s[3], s[1], day), g = golden * (kind === "clear" ? 0.75 : kind === "partly" ? 0.55 : 0.2)
                                    return [mixed(top, "#5B4A8A", g * 0.5), mixed(low, "#F08A5A", g)] }
}
