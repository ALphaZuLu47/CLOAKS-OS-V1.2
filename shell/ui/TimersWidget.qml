import QtQuick
import "../design"
import "../client"

WidgetFrame {
    id: w
    title: "Timers"
    property var timers: []
    property date now: new Date()
    function load() { Api.get("/timers", function(ok, d) { if (ok) w.timers = d }) }
    Component.onCompleted: load()
    Timer { interval: 1000; running: w.timers.length > 0 && w.visible; repeat: true; onTriggered: w.now = new Date() }
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.timer") === 0 || topic.indexOf("pim.alarm") === 0) w.load() } }
    function secs(t) { return Math.max(0, Math.round((new Date(t.fires_at) - now) / 1000)) }
    function remaining(t) { var s = secs(t), h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), sec = s % 60; return (h ? h + ":" + (m < 10 ? "0" : "") : "") + m + ":" + (sec < 10 ? "0" : "") + sec }
    function start(min) { Api.post("/timers", { seconds: min * 60, label: "" }, function() { w.load() }) }
    Row { visible: w.timers.length > 0; spacing: Theme.s4; anchors.verticalCenter: parent.verticalCenter
        Repeater { model: w.timers.slice(0, Math.max(1, Math.floor(w.width / 215)))
            Row { spacing: Theme.s3
                Dial { width: 76; height: 76; thick: 8; live: false; filled: modelData.kind === "timer"; anchors.verticalCenter: parent.verticalCenter; from: 0; to: 1; color: Theme.hue(index + 3)
                    value: modelData.duration_s ? w.secs(modelData) / modelData.duration_s : 1
                    Rectangle { parent: parent; anchors.centerIn: parent; width: 44; height: 44; radius: 22; color: Theme.hue(index + 3); Icon { anchors.centerIn: parent; name: modelData.kind === "alarm" ? "clock" : "timer"; size: 22; on: parent.color } } }
                Column { anchors.verticalCenter: parent.verticalCenter
                    CText { text: modelData.kind === "timer" ? w.remaining(modelData) : Api.fmtTime(modelData.fires_at); role: "title"; font.weight: Font.Medium }
                    CText { text: modelData.label || (modelData.kind === "alarm" ? "Alarm" : "Timer"); secondary: true; width: 90 } }
                IconButton { width: 36; height: 36; anchors.verticalCenter: parent.verticalCenter; icon: "close"; enabled: !w.editing; onClicked: Api.del("/timers/" + modelData.id, function() { w.load() }) } } } }
    Row { visible: w.timers.length === 0; spacing: Theme.s2; anchors.verticalCenter: parent.verticalCenter; id: quickRow
        Repeater { model: [5, 10, 30]
            Rectangle { width: 74; height: 74; radius: Theme.radiusTile; color: ta.pressed ? Theme.pressed : Theme.tile
                Column { anchors.centerIn: parent; spacing: -3; CText { text: modelData; role: "title"; anchors.horizontalCenter: parent.horizontalCenter } CText { text: "min"; role: "small"; secondary: true; anchors.horizontalCenter: parent.horizontalCenter } }
                MouseArea { id: ta; anchors.fill: parent; enabled: !w.editing; onClicked: w.start(modelData) } } } }
}
