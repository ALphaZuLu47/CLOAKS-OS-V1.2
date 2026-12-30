import QtQuick
import "../design"
import "../client"

// Month, week or day, with every event as a coloured chip. Tap a day to see it and add to it.
Item {
    id: p
    signal back()
    property date day: Api.dayStart(new Date())
    property string mode: "month"
    property var events: []
    property int asked: 0
    readonly property bool sunday: Api.settings["locale.units"] === "imperial"         // weeks start on Sunday in the US
    function plus(d, n) { return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n) }
    readonly property date first: { var d = mode === "month" ? new Date(day.getFullYear(), day.getMonth(), 1) : day; if (mode === "day") return day; return plus(d, -((d.getDay() + (sunday ? 0 : 6)) % 7)) }
    readonly property int count: mode === "month" ? 42 : mode === "week" ? 7 : 1
    function load() {
        var n = ++asked
        Api.get("/events?start=" + Api.isoLocal(first) + "&end=" + Api.isoLocal(plus(first, count)), function(ok, d) { if (ok && n === p.asked) p.events = d })
    }
    onFirstChanged: load(); onCountChanged: load()
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.event") === 0) p.load() } }
    function on(d) { var a = Api.isoLocal(d).slice(0, 10); return events.filter(function(e) { return e.starts_at.slice(0, 10) === a }) }
    readonly property var today: on(day)
    function move(n) { day = mode === "month" ? new Date(day.getFullYear(), day.getMonth() + n, 1) : plus(day, n * (mode === "week" ? 7 : 1)) }
    readonly property string now: new Date().toDateString()
    Rectangle { anchors.fill: parent; color: Theme.background }
    PageHeader {
        id: header; x: Theme.s5; width: parent.width - Theme.s5 * 2; onBack: p.back()
        Row { spacing: Theme.s2; anchors.verticalCenter: parent.verticalCenter
            CButton { text: "Today"; height: 52; onClicked: p.day = Api.dayStart(new Date()) }
            SegBar { value: p.mode; model: [["month", "Month"], ["week", "Week"], ["day", "Day"]]; onChosen: (v) => p.mode = v }
            CButton { text: "New event"; height: 52; icon: "plus"; kind: "primary"; onClicked: addSheet.open() } }
    }
    Row { x: Theme.s5 + 72; height: header.height; spacing: Theme.s1
        IconButton { icon: "back"; anchors.verticalCenter: parent.verticalCenter; onClicked: p.move(-1) }
        IconButton { icon: "forward"; anchors.verticalCenter: parent.verticalCenter; onClicked: p.move(1) }
        CText { text: "  " + (p.mode === "day" ? Qt.formatDate(p.day, "ddd, MMM d") : Qt.formatDate(p.day, "MMMM")); role: "title"; font.weight: Font.Bold; anchors.verticalCenter: parent.verticalCenter }
        CText { text: Qt.formatDate(p.day, " yyyy"); role: "title"; font.weight: Font.Normal; color: Theme.hue(0); anchors.verticalCenter: parent.verticalCenter } }

    Item {
        id: body
        x: Theme.s5; width: parent.width - Theme.s5 * 2; anchors.top: header.bottom; anchors.topMargin: Theme.s2; anchors.bottom: parent.bottom; anchors.bottomMargin: Theme.s4
        // ---- month and week ----
        Item {
            visible: p.mode !== "day"; width: p.mode === "month" ? parent.width - agenda.width - Theme.s4 : parent.width; height: parent.height
            Row { id: names; width: parent.width; height: 28
                Repeater { model: 7; CText { width: names.width / 7; horizontalAlignment: Text.AlignHCenter; secondary: true; font.weight: Font.Medium; font.pixelSize: Theme.sizeSmall + 1; text: Qt.formatDate(p.plus(p.first, index), "ddd") } } }
            Grid {
                id: g; anchors.top: names.bottom; anchors.bottom: parent.bottom; width: parent.width; columns: 7; spacing: 5
                readonly property int weeks: p.mode === "week" ? 1 : p.plus(p.first, 35).getMonth() === p.day.getMonth() ? 6 : 5
                Repeater { model: g.weeks * 7
                    Rectangle {
                        id: cell
                        readonly property date d: p.plus(p.first, index)
                        readonly property bool sel: d.toDateString() === p.day.toDateString()
                        readonly property bool isNow: d.toDateString() === p.now
                        readonly property var list: p.on(d)
                        readonly property int fits: Math.max(1, Math.floor((height - 38) / 23))
                        width: (g.width - 30) / 7; height: (g.height - 5 * (g.weeks - 1)) / g.weeks
                        radius: Theme.radiusTile * 0.8; color: ca.pressed ? Theme.pressed : Theme.card; clip: true
                        opacity: p.mode === "month" && d.getMonth() !== p.day.getMonth() ? 0.42 : 1
                        border.width: sel ? 2 : Theme.borderWidth; border.color: sel ? (Theme.restrained ? Theme.accent : Theme.hue(0)) : Theme.borderColor
                        Rectangle { x: 6; y: 6; width: 28; height: 28; radius: Theme.buttonShape === "square" ? 2 : 14; color: cell.isNow ? (Theme.restrained ? Theme.accent : Theme.hue(0)) : "transparent"
                            CText { anchors.centerIn: parent; text: cell.d.getDate(); font.weight: cell.isNow ? Font.Bold : Font.Medium; color: cell.isNow ? Theme.inkOn(parent.color) : Theme.textPrimary } }
                        Column { x: 5; y: 37; width: parent.width - 10; spacing: 3
                            Repeater { model: cell.list.slice(0, cell.list.length > cell.fits ? cell.fits - 1 : cell.fits)
                                Rectangle { readonly property color c: Theme.hueFor(modelData.title); width: parent.width; height: p.mode === "week" ? 44 : 20; radius: Theme.buttonShape === "square" ? 1 : 5; color: Theme.mix(Theme.card, c, 0.3); clip: true
                                    Rectangle { width: 4; height: parent.height; color: parent.c }
                                    Column { x: 9; width: parent.width - 12; anchors.verticalCenter: parent.verticalCenter
                                        CText { visible: p.mode === "week"; text: modelData.all_day ? "All day" : Api.fmtTime(modelData.starts_at); role: "small"; secondary: true }
                                        CText { text: modelData.title; width: parent.width; font.pixelSize: Theme.sizeSmall; elide: Text.ElideRight } } } }
                            CText { visible: cell.list.length > cell.fits; text: "+" + (cell.list.length - cell.fits + 1) + " more"; font.pixelSize: Theme.sizeSmall; secondary: true; x: 4 } }
                        MouseArea { id: ca; anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { if (cell.sel && p.mode === "week") p.mode = "day"; p.day = cell.d } }
                    } } }
        }
        // ---- the chosen day ----
        Card {
            id: agenda
            visible: p.mode !== "week"; anchors.right: parent.right; height: parent.height; width: p.mode === "day" ? parent.width : Math.max(280, parent.width * 0.26); padding: Theme.s4
            Column { id: ah; width: parent.width; spacing: -4
                CText { text: Qt.formatDate(p.day, "dddd"); secondary: true }
                CText { text: Qt.formatDate(p.day, "MMMM d"); role: "title" } }
            ListView {
                anchors.top: ah.bottom; anchors.topMargin: Theme.s3; anchors.bottom: parent.bottom; width: parent.width; clip: true; spacing: Theme.s2; model: p.today; boundsBehavior: Flickable.StopAtBounds
                delegate: Rectangle {
                    readonly property color c: Theme.hueFor(modelData.title)
                    width: ListView.view.width; height: ec.height + 20; radius: Theme.radiusTile; color: Theme.mix(Theme.raised, c, 0.2)
                    Rectangle { x: 8; y: 10; width: 5; height: parent.height - 20; radius: 2.5; color: parent.c }
                    Column { id: ec; x: 24; y: 10; width: parent.width - 72
                        CText { text: modelData.all_day ? "All day" : Api.fmtTime(modelData.starts_at) + " – " + Api.fmtTime(modelData.ends_at); font.pixelSize: Theme.sizeSmall; color: Theme.mix(parent.parent.c, Theme.textPrimary, 0.4) }
                        CText { text: modelData.title; width: parent.width; font.weight: Font.Medium; wrapMode: Text.WordWrap; maximumLineCount: 2 }
                        CText { text: modelData.location; visible: text !== ""; font.pixelSize: Theme.sizeSmall; secondary: true; width: parent.width } }
                    IconButton { icon: "trash"; opacity: 0.7; width: 44; height: 44; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; onClicked: Api.del("/events/" + modelData.id, function() { p.load() }) } }
                CText { visible: p.today.length === 0; text: "Nothing planned"; secondary: true }
            }
        }
    }
    Sheet {
        id: addSheet
        sheetHeight: 470
        property int hour: 9
        property int minute: 0
        property bool allDay: false
        function clock() { var d = new Date(); d.setHours(hour, minute, 0); return Api.fmtTime(d) }
        Column {
            anchors.fill: parent; spacing: Theme.s4
            CText { text: "New event on " + Qt.formatDate(p.day, "dddd, MMMM d"); role: "heading" }
            Field { id: evTitle; width: parent.width; placeholderText: "Title" }
            Field { id: evLoc; width: parent.width; placeholderText: "Location (optional)" }
            Row { spacing: Theme.s4
                CText { text: "All day"; anchors.verticalCenter: parent.verticalCenter }
                Toggle { checked: addSheet.allDay; anchors.verticalCenter: parent.verticalCenter; onToggled: (v) => addSheet.allDay = v }
                Item { width: Theme.s4; height: 1 }
                Row { spacing: Theme.s2; opacity: addSheet.allDay ? 0.3 : 1; enabled: !addSheet.allDay
                    IconButton { icon: "back"; rotation: -90; filled: true; onClicked: addSheet.hour = (addSheet.hour + 23) % 24 }
                    CText { text: { addSheet.hour; addSheet.minute; return addSheet.clock() } role: "title"; width: 130; horizontalAlignment: Text.AlignHCenter; anchors.verticalCenter: parent.verticalCenter }
                    IconButton { icon: "back"; rotation: 90; filled: true; onClicked: addSheet.hour = (addSheet.hour + 1) % 24 }
                    CButton { text: "+15 min"; onClicked: addSheet.minute = (addSheet.minute + 15) % 60 } } }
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
