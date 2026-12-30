import QtQuick
import ".." as Up
import "../../design"
import "../../client"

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
        Up.PageHeader { title: "Timers and alarms"; onBack: p.back() }
        Row { spacing: Theme.s5
            Card { width: 560; height: 200
                Column { spacing: Theme.s4
                    CText { text: "QUICK TIMER"; role: "small"; secondary: true; font.letterSpacing: 1.2 }
                    Flow { width: 510; spacing: Theme.s3
                        Repeater { model: [1, 3, 5, 10, 15, 30, 45, 60]
                            CButton { text: modelData < 60 ? modelData + " min" : "1 hour"; width: 116
                                onClicked: Api.post("/timers", { kind: "timer", seconds: modelData * 60 }, function() { p.load() }) } } } } }
            Card { width: 560; height: 200
                Column { spacing: Theme.s4
                    CText { text: "ALARM"; role: "small"; secondary: true; font.letterSpacing: 1.2 }
                    Row { spacing: Theme.s3
                        IconButton { icon: "back"; rotation: -90; filled: true; onClicked: p.alarmH = (p.alarmH + 23) % 24 }
                        CText { text: (p.alarmH < 10 ? "0" : "") + p.alarmH + ":" + (p.alarmM < 10 ? "0" : "") + p.alarmM; role: "hero"
                                anchors.verticalCenter: parent.verticalCenter }
                        IconButton { icon: "back"; rotation: 90; filled: true; onClicked: p.alarmH = (p.alarmH + 1) % 24 }
                        CButton { text: "+15 min"; onClicked: p.alarmM = (p.alarmM + 15) % 60; anchors.verticalCenter: parent.verticalCenter }
                        CButton { text: "Set"; kind: "primary"; anchors.verticalCenter: parent.verticalCenter
                            onClicked: Api.post("/timers", { kind: "alarm", at: (p.alarmH < 10 ? "0" : "") + p.alarmH + ":" + (p.alarmM < 10 ? "0" : "") + p.alarmM },
                                                function() { p.load() }) } } } } }
        CText { text: "RUNNING"; role: "small"; secondary: true; font.letterSpacing: 1.2 }
        Column { width: parent.width; spacing: Theme.s2
            Repeater { model: p.timers
                Card { width: parent.width; height: 80; padding: Theme.s4
                    Row { anchors.verticalCenter: parent.verticalCenter; spacing: Theme.s5
                        Icon { name: modelData.kind === "alarm" ? "clock" : "timer"; anchors.verticalCenter: parent.verticalCenter }
                        CText { text: modelData.kind === "timer" ? p.remaining(modelData) : Api.fmtTime(modelData.fires_at); role: "title"; width: 160 }
                        CText { text: modelData.label || (modelData.kind === "alarm" ? "Alarm" : "Timer"); secondary: true
                                anchors.verticalCenter: parent.verticalCenter } }
                    CButton { text: "Cancel"; kind: "quiet"; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                              onClicked: Api.del("/timers/" + modelData.id, function() { p.load() }) } } }
            CText { visible: p.timers.length === 0; text: "Nothing running"; secondary: true } }
    }
}
