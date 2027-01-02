import QtQuick
import "../design"
import "../client"

// Today's date, big, with a coloured bar for every event. Tall or wide, it runs on into the week.
WidgetFrame {
    id: w
    property var events: []
    property date now: new Date()
    readonly property bool side: width > 480
    readonly property bool tall: height > 300
    readonly property int days: tall || side ? 7 : 1
    function load() { var s = Api.dayStart(new Date()); Api.get("/events?start=" + Api.isoLocal(s) + "&end=" + Api.isoLocal(new Date(s.getTime() + days * 86400000)), function(ok, d) { if (ok) w.events = d }) }
    Component.onCompleted: load()
    onDaysChanged: load()
    Timer { interval: 60000; running: true; repeat: true; onTriggered: { var n = new Date(); if (n.getDate() !== w.now.getDate()) w.load(); w.now = n } }
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.event") === 0) w.load() } }
    function dayName(iso) { var d = Api.dayStart(new Date(iso)), n = Math.round((d - Api.dayStart(now)) / 86400000); return n <= 0 ? "Today" : n === 1 ? "Tomorrow" : Qt.formatDate(d, "dddd") }
    // rows: day headings and events, today first; past events of today stay, dimmed
    readonly property var rows: { var o = [], last = ""; events.forEach(function(e) { var n = w.dayName(e.starts_at); if (n !== last) { if (n !== "Today" || w.tall || w.side) o.push({ head: n }); last = n } o.push(e) }); return o }
    Row { visible: !w.side; id: small; spacing: Theme.s3
        CText { text: w.now.getDate(); role: "hero"; font.weight: Font.Bold; font.pixelSize: Math.round((w.tall ? 64 : 48) * Theme.fontScale); lineHeight: 0.9; color: Theme.hue(0) }
        Column { anchors.verticalCenter: parent.verticalCenter
            CText { text: Qt.formatDate(w.now, "dddd"); font.weight: Font.DemiBold }
            CText { text: Qt.formatDate(w.now, "MMMM"); secondary: true; font.pixelSize: Theme.sizeSmall + 1 } } }
    Column { visible: w.side; id: large; width: parent.width * 0.34; anchors.verticalCenter: parent.verticalCenter; spacing: -6
        CText { anchors.horizontalCenter: parent.horizontalCenter; text: Qt.formatDate(w.now, "ddd MMM").toUpperCase(); font.weight: Font.Bold; role: "heading"; color: Theme.hue(0) }
        CText { anchors.horizontalCenter: parent.horizontalCenter; text: w.now.getDate(); role: "display"; font.weight: Font.Bold; color: Theme.hue(0) } }
    ListView {
        clip: true; interactive: w.tall; boundsBehavior: Flickable.StopAtBounds; spacing: Theme.s2
        anchors.left: w.side ? large.right : parent.left; anchors.leftMargin: w.side ? Theme.s4 : 0; anchors.right: parent.right
        anchors.top: w.side ? parent.top : small.bottom; anchors.topMargin: w.side ? 0 : Theme.s2; anchors.bottom: parent.bottom
        model: w.rows
        delegate: Item {
            width: ListView.view.width; height: modelData.head ? 24 : 38
            CText { visible: !!modelData.head; text: modelData.head || ""; role: "small"; secondary: true; font.weight: Font.Medium; anchors.bottom: parent.bottom; anchors.bottomMargin: 2 }
            Row { visible: !modelData.head; anchors.fill: parent; spacing: Theme.s3; opacity: !modelData.head && !modelData.all_day && new Date(modelData.ends_at) < w.now ? 0.45 : 1
                Rectangle { width: 5; height: parent.height; radius: 2.5; color: Theme.hueFor(modelData.title) }
                Column { width: parent.width - 20; anchors.verticalCenter: parent.verticalCenter; spacing: -1
                    CText { text: modelData.head ? "" : modelData.all_day ? "All day" : Api.fmtTime(modelData.starts_at) + " – " + Api.fmtTime(modelData.ends_at); role: "small"; color: Theme.mix(Theme.hueFor(modelData.title), Theme.textPrimary, 0.3) }
                    CText { text: modelData.title || ""; width: parent.width } } }
        }
    }
    CText { visible: w.events.length === 0; text: w.days > 1 ? "A free week" : "Nothing planned"; secondary: true
            x: w.side ? large.width + Theme.s4 : 0; y: w.side ? (parent.height - height) / 2 : small.height + Theme.s2 }
}
