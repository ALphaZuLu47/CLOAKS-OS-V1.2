import QtQuick
import "../design"
import "../client"

Item {
    id: p
    signal back()
    property var timers: []
    property date now: new Date()
    property int alarmH: 7
    property int alarmM: 0
    function load() { Api.get("/timers", function(ok, d) { if (ok) p.timers = d }) }
    Component.onCompleted: load()
    Timer { interval: 1000; running: true; repeat: true; onTriggered: p.now = new Date() }
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.timer") === 0 || topic.indexOf("pim.alarm") === 0) p.load() } }
    function remaining(t) {
        var s = Math.max(0, Math.round((new Date(t.fires_at) - now) / 1000))
        var h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), sec = s % 60
        return (h ? h + ":" + (m < 10 ? "0" : "") : "") + m + ":" + (sec < 10 ? "0" : "") + sec
    }
    Rectangle { anchors.fill: parent; color: Theme.background }
    Column {
        anchors.fill: parent; anchors.margins: Theme.s6; anchors.topMargin: Theme.s3
        spacing: Theme.s5
        PageHeader { app: "cloak.timers"; title: "Timers and alarms"; onBack: p.back() }
        // Everything counting down, as rings
        Flow { width: parent.width; spacing: Theme.s4; visible: p.timers.length > 0
            Repeater { model: p.timers
                Card { width: 250; height: 290; padding: Theme.s4
                    readonly property color c: Theme.hue(index + 3)
                    readonly property real secs: Math.max(0, (new Date(modelData.fires_at) - p.now) / 1000)
                    Dial { width: 200; height: 200; anchors.horizontalCenter: parent.horizontalCenter; thick: 14; from: 0; to: 1; live: false; filled: true; color: parent.parent.c
                           value: modelData.duration_s ? parent.parent.secs / modelData.duration_s : 1
                        Column { anchors.centerIn: parent; spacing: -2
                            CText { anchors.horizontalCenter: parent.horizontalCenter; text: modelData.kind === "timer" ? p.remaining(modelData) : Api.fmtTime(modelData.fires_at); role: "title"; font.pixelSize: modelData.kind === "timer" ? 38 : 26; font.weight: Font.Medium }
                            CText { anchors.horizontalCenter: parent.horizontalCenter; width: 130; horizontalAlignment: Text.AlignHCenter; text: modelData.label || (modelData.kind === "alarm" ? "Alarm" : "Timer"); secondary: true } } }
                    CButton { text: "Cancel"; anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter; onClicked: Api.del("/timers/" + modelData.id, function() { p.load() }) } } } }
        Row { id: make; width: parent.width; spacing: Theme.s4
            Card { width: (make.width - Theme.s4) / 2; height: 232
                CText { text: "Start a timer"; role: "heading" }
                Grid { id: quick; anchors.bottom: parent.bottom; width: parent.width; columns: 4; spacing: Theme.s2
                    Repeater { model: [1, 3, 5, 10, 15, 30, 45, 60]
                        Rectangle { width: (quick.width - Theme.s2 * 3) / 4; height: 68; radius: Theme.radiusTile; color: qa.pressed ? Theme.pressed : Theme.mix(Theme.tile, Theme.hue(index), Theme.restrained ? 0 : 0.2)
                            Column { anchors.centerIn: parent; spacing: -4
                                CText { anchors.horizontalCenter: parent.horizontalCenter; text: modelData < 60 ? modelData : 1; role: "title" }
                                CText { anchors.horizontalCenter: parent.horizontalCenter; text: modelData < 60 ? "min" : "hour"; font.pixelSize: Theme.sizeSmall; secondary: true } }
                            MouseArea { id: qa; anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: Api.post("/timers", { kind: "timer", seconds: modelData * 60 }, function() { p.load() }) } } } } }
            Card { width: (make.width - Theme.s4) / 2; height: 232
                CText { text: "Set an alarm"; role: "heading" }
                CText { id: when; anchors.horizontalCenter: parent.horizontalCenter; y: 34; font.pixelSize: Math.round(72 * Theme.fontScale); font.weight: Theme.clockWeight
                        text: { var d = new Date(); d.setHours(p.alarmH, p.alarmM, 0); return Api.fmtTime(d) } }
                Row { anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter; spacing: Theme.s2
                    CButton { text: "− hour"; onClicked: p.alarmH = (p.alarmH + 23) % 24 }
                    CButton { text: "+ hour"; onClicked: p.alarmH = (p.alarmH + 1) % 24 }
                    CButton { text: "− 5 min"; onClicked: p.alarmM = (p.alarmM + 55) % 60 }
                    CButton { text: "+ 5 min"; onClicked: p.alarmM = (p.alarmM + 5) % 60 }
                    CButton { text: "Set"; kind: "primary"
                        onClicked: Api.post("/timers", { kind: "alarm", at: (p.alarmH < 10 ? "0" : "") + p.alarmH + ":" + (p.alarmM < 10 ? "0" : "") + p.alarmM }, function() { p.load() }) } } } }
    }
}
