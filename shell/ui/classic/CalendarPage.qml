import QtQuick
import ".." as Up
import "../../design"
import "../../client"

// Week strip + day agenda. Add events with a simple sheet.
Item {
    id: p
    signal back()
    property date day: Api.dayStart(new Date())
    property var events: []
    function load() {
        var s = Api.dayStart(day), e = new Date(s.getTime() + 86400000)
        Api.get("/events?start=" + Api.isoLocal(s) + "&end=" + Api.isoLocal(e), function(ok, d) { if (ok) p.events = d })
    }
    onDayChanged: load()
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.event") === 0) p.load() } }
    Rectangle { anchors.fill: parent; color: Theme.background }
    Column {
        anchors.fill: parent; anchors.margins: Theme.s6; anchors.topMargin: Theme.s3
        spacing: Theme.s4
        Up.PageHeader { title: Qt.formatDate(p.day, "MMMM yyyy"); onBack: p.back()
            CButton { text: "Today"; onClicked: p.day = Api.dayStart(new Date()) }
            CButton { text: "New event"; icon: "plus"; kind: "primary"; onClicked: addSheet.open() } }
        Row {
            spacing: Theme.s2
            IconButton { icon: "back"; onClicked: p.day = new Date(p.day.getTime() - 7 * 86400000) }
            Repeater {
                model: 7
                Rectangle {
                    property date d: new Date(p.day.getTime() + (index - ((p.day.getDay() + 6) % 7)) * 86400000)
                    property bool sel: d.toDateString() === p.day.toDateString()
                    property bool today: d.toDateString() === new Date().toDateString()
                    width: 132; height: 76; radius: Theme.radiusControl
                    color: sel ? Theme.accent : Theme.card
                    Column { anchors.centerIn: parent
                        CText { text: Qt.formatDate(d, "ddd"); role: "small"; anchors.horizontalCenter: parent.horizontalCenter
                                color: sel ? Theme.textOnAccent : Theme.textSecondary }
                        CText { text: d.getDate(); role: "heading"; anchors.horizontalCenter: parent.horizontalCenter
                                color: sel ? Theme.textOnAccent : Theme.textPrimary; font.underline: today && !sel } }
                    MouseArea { anchors.fill: parent; onClicked: p.day = d }
                }
            }
            Item { width: 48; height: 48
                IconButton { icon: "back"; rotation: 180; onClicked: p.day = new Date(p.day.getTime() + 7 * 86400000) } }
        }
        CText { text: Qt.formatDate(p.day, "dddd d MMMM"); role: "heading" }
        ListView {
            width: parent.width; height: parent.height - 260; clip: true; spacing: Theme.s2
            model: p.events
            delegate: Card {
                width: ListView.view.width; height: 76; padding: Theme.s4
                Row { anchors.verticalCenter: parent.verticalCenter; spacing: Theme.s5; width: parent.width
                    CText { width: 150; text: modelData.all_day ? "All day" : Api.fmtTime(modelData.starts_at) + " – " + Api.fmtTime(modelData.ends_at)
                            secondary: true; anchors.verticalCenter: parent.verticalCenter }
                    Rectangle { width: 3; height: 40; radius: 1.5; color: Theme.accent }
                    Column { anchors.verticalCenter: parent.verticalCenter; width: parent.width - 300
                        CText { text: modelData.title; width: parent.width }
                        CText { text: modelData.location; visible: text !== ""; role: "small"; secondary: true } } }
                IconButton { icon: "trash"; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                             onClicked: Api.del("/events/" + modelData.id, function() { p.load() }) }
            }
            CText { visible: p.events.length === 0; text: "Nothing scheduled"; secondary: true; anchors.centerIn: parent }
        }
    }
    Sheet {
        id: addSheet
        sheetHeight: 470
        property int hour: 9
        property int minute: 0
        property bool allDay: false
        Column {
            anchors.fill: parent; spacing: Theme.s4
            CText { text: "New event · " + Qt.formatDate(p.day, "ddd d MMM"); role: "heading" }
            Field { id: evTitle; width: parent.width; placeholderText: "Title" }
            Field { id: evLoc; width: parent.width; placeholderText: "Location (optional)" }
            Row { spacing: Theme.s4
                CText { text: "All day"; anchors.verticalCenter: parent.verticalCenter }
                Toggle { checked: addSheet.allDay; onToggled: (v) => addSheet.allDay = v }
                Item { width: Theme.s5; height: 1 }
                Row { spacing: Theme.s2; opacity: addSheet.allDay ? 0.3 : 1; enabled: !addSheet.allDay
                    IconButton { icon: "back"; rotation: -90; filled: true; onClicked: addSheet.hour = (addSheet.hour + 23) % 24 }
                    CText { text: (addSheet.hour < 10 ? "0" : "") + addSheet.hour + ":" + (addSheet.minute < 10 ? "0" : "") + addSheet.minute
                            role: "title"; width: 90; horizontalAlignment: Text.AlignHCenter; anchors.verticalCenter: parent.verticalCenter }
                    IconButton { icon: "back"; rotation: 90; filled: true; onClicked: addSheet.hour = (addSheet.hour + 1) % 24 }
                    CButton { text: ":" + (addSheet.minute === 30 ? "00" : "30"); onClicked: addSheet.minute = addSheet.minute === 30 ? 0 : 30 } } }
            CText { id: evErr; color: Theme.critical; role: "small"; text: "" }
            CButton { text: "Add to calendar"; kind: "primary"; enabled: evTitle.text.trim() !== ""
                onClicked: {
                    var s = new Date(p.day); s.setHours(addSheet.hour, addSheet.minute, 0)
                    Api.post("/events", { title: evTitle.text, starts_at: Api.isoLocal(s), all_day: addSheet.allDay, location: evLoc.text },
                        function(ok, d) { if (ok) { addSheet.close(); evTitle.text = ""; evLoc.text = ""; p.load() } else evErr.text = d.detail })
                } }
        }
    }
}
