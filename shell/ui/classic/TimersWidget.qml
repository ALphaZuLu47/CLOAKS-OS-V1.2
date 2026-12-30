import QtQuick
import "../../design"
import "../../client"

WidgetFrame {
    id: w
    title: "Timers"
    icon: "timer"
    property var timers: []
    property date now: new Date()
    function load() { Api.get("/timers", function(ok, d) { if (ok) w.timers = d }) }
    Component.onCompleted: load()
    Timer { interval: 1000; running: w.timers.length > 0; repeat: true; onTriggered: w.now = new Date() }
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.timer") === 0 || topic.indexOf("pim.alarm") === 0) w.load() } }
    function remaining(t) {
        var s = Math.max(0, Math.round((new Date(t.fires_at) - now) / 1000))
        var h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), sec = s % 60
        return (h ? h + ":" + (m < 10 ? "0" : "") : "") + m + ":" + (sec < 10 ? "0" : "") + sec
    }
    Column {
        width: parent.width
        spacing: Theme.s2
        Repeater {
            model: w.timers.slice(0, 3)
            Row {
                spacing: Theme.s3
                CText { text: modelData.kind === "timer" ? w.remaining(modelData) : Api.fmtTime(modelData.fires_at); role: "heading" }
                CText { text: modelData.label || (modelData.kind === "alarm" ? "Alarm" : "Timer"); secondary: true
                        anchors.verticalCenter: parent.verticalCenter }
            }
        }
        CText { visible: w.timers.length === 0; text: "None running"; secondary: true }
    }
}
