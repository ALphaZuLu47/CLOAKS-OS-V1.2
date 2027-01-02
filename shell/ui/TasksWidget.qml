import QtQuick
import "../design"
import "../client"

// The list itself, with who each task is for: tap a circle to tick it off (again to undo), + to add one.
// Tapping anywhere else opens Tasks.
WidgetFrame {
    id: w
    title: "Tasks"
    readonly property int open: tasks.filter(function(t) { return !t.done && !ticked[t.id] }).length
    note: open ? open + " to do" : ""
    property var tasks: []
    property var people: []
    readonly property var tones: ["#5B8DEF", "#E8795A", "#3FAE7A", "#B07BE0", "#D9A22B", "#D45C8A"]      // as in Tasks (TasksPage.qml)
    function person(id) { return id ? people.filter(function(u) { return u.id === id })[0] || null : null }
    function loadPeople() { Api.get("/users", function(ok, d) { if (ok) w.people = d }) }
    property var ticked: ({})              // just ticked off here: they stay a moment, so a slip can be undone
    property bool adding: false
    function load() { Api.get("/tasks?include_done=false", function(ok, d) { if (ok) { w.tasks = d; if (d.some(function(t) { return t.assigned_to && !w.person(t.assigned_to) })) w.loadPeople() } }) }
    function tick(t) {
        var on = !ticked[t.id], k = Object.assign({}, ticked); if (on) k[t.id] = true; else delete k[t.id]
        ticked = k; linger.restart()
        Api.patch("/tasks/" + t.id, { done: on }, function(ok) { if (!ok) { var q = Object.assign({}, w.ticked); delete q[t.id]; w.ticked = q } })
    }
    function add() {
        var t = field.text.trim(); if (!t) { adding = false; return }
        field.text = ""; Api.post("/tasks", { title: t }, function(ok) { if (ok) w.load() })
    }
    Timer { id: linger; interval: 3500; onTriggered: { w.ticked = ({}); w.load() } }
    Component.onCompleted: { load(); loadPeople() }
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.task") === 0 && !linger.running) w.load() } }
    onEditingChanged: if (editing) adding = false
    readonly property string today: Api.isoLocal(new Date()).slice(0, 10)
    action: IconButton { width: 34; height: 34; icon: w.adding ? "close" : "plus"; filled: true; visible: Api.can("pim:write"); onClicked: { w.adding = !w.adding; if (w.adding) field.forceActiveFocus() } }
    Field { id: field; visible: w.adding; width: parent.width; implicitHeight: 42; placeholderText: "New task"; onAccepted: w.add()
            onActiveFocusChanged: if (!activeFocus && text === "") w.adding = false }
    ListView {
        id: list
        y: w.adding ? field.height + Theme.s2 : 0
        width: parent.width; height: Math.floor((parent.height - y) / 40) * 40; clip: true; model: w.tasks; interactive: contentHeight > height; boundsBehavior: Flickable.StopAtBounds
        delegate: Item {
            id: row
            width: ListView.view.width; height: 40
            readonly property bool done: !!w.ticked[modelData.id]
            readonly property color c: Theme.hueFor(modelData.list_name || modelData.title)
            MouseArea { anchors.fill: parent; enabled: !w.editing; onClicked: w.clicked() }
            Rectangle { id: box; width: 26; height: 26; radius: Theme.buttonShape === "square" ? 4 : 13; color: row.done ? row.c : "transparent"
                        border.color: row.c; border.width: 2; anchors.verticalCenter: parent.verticalCenter
                        Icon { anchors.centerIn: parent; size: 16; name: "check"; visible: row.done; on: row.c } }
            MouseArea { width: 50; height: parent.height; x: -6; enabled: !w.editing && Api.can("pim:write"); cursorShape: Qt.PointingHandCursor; onClicked: w.tick(modelData) }
            CText { text: modelData.title; anchors.left: box.right; anchors.leftMargin: Theme.s3; opacity: row.done ? 0.5 : 1; font.strikeout: row.done
                    anchors.right: due.left; anchors.rightMargin: Theme.s2; anchors.verticalCenter: parent.verticalCenter }
            // who it's for: their circle, and their name where there's room
            readonly property var who: w.person(modelData.assigned_to)
            Row { id: whose; visible: !!row.who; width: visible ? implicitWidth : 0; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; spacing: Theme.s2; opacity: row.done ? 0.5 : 1
                CText { visible: w.width > 330; text: row.who ? row.who.name : ""; role: "small"; secondary: true; width: Math.min(implicitWidth, 110); elide: Text.ElideRight; anchors.verticalCenter: parent.verticalCenter }
                Rectangle { width: 28; height: 28; radius: Theme.buttonShape === "square" ? 4 : 14; color: row.who ? w.tones[row.who.id % w.tones.length] : "transparent"
                            CText { anchors.centerIn: parent; text: row.who ? row.who.name.charAt(0).toUpperCase() : ""; role: "small"; font.weight: Font.DemiBold; color: "#FFFFFF" } } }
            CText { id: due; anchors.right: whose.left; anchors.rightMargin: whose.visible && text !== "" ? Theme.s3 : 0; anchors.verticalCenter: parent.verticalCenter; role: "small"; visible: text !== ""
                    text: !modelData.due_date ? "" : modelData.due_date < w.today ? "Late" : modelData.due_date === w.today ? "Today" : Qt.formatDate(new Date(modelData.due_date + "T12:00"), "ddd")
                    color: modelData.due_date && modelData.due_date < w.today ? Theme.critical : Theme.textSecondary }
        }
    }
    Column { visible: w.tasks.length === 0 && !w.adding; anchors.centerIn: parent; spacing: Theme.s1
        Icon { name: "check"; size: 28; anchors.horizontalCenter: parent.horizontalCenter; opacity: 0.7 } CText { text: "All done"; secondary: true } }
}
