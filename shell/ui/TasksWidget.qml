import QtQuick
import "../design"
import "../client"

WidgetFrame {
    id: w
    title: "Tasks"
    note: tasks.length ? tasks.length + " to do" : ""
    property var tasks: []
    function load() { Api.get("/tasks?include_done=false", function(ok, d) { if (ok) w.tasks = d }) }
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.task") === 0) w.load() } }
    readonly property string today: Api.isoLocal(new Date()).slice(0, 10)
    ListView {
        width: parent.width; height: Math.floor(parent.height / 38) * 38; clip: true; model: w.tasks; interactive: contentHeight > height; boundsBehavior: Flickable.StopAtBounds
        delegate: Item {
            id: row
            width: ListView.view.width; height: 38
            property bool done: false
            readonly property color c: Theme.hueFor(modelData.list_name || modelData.title)
            Rectangle { id: box; width: 24; height: 24; radius: Theme.buttonShape === "square" ? 4 : 12; color: row.done ? row.c : "transparent"
                        border.color: row.c; border.width: 2; anchors.verticalCenter: parent.verticalCenter
                        Icon { anchors.centerIn: parent; size: 16; name: "check"; visible: row.done; on: row.c } }
            CText { text: modelData.title; anchors.left: box.right; anchors.leftMargin: Theme.s3; opacity: row.done ? 0.5 : 1
                    anchors.right: due.left; anchors.rightMargin: Theme.s2; anchors.verticalCenter: parent.verticalCenter }
            CText { id: due; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; role: "small"; visible: text !== ""
                    text: !modelData.due_date ? "" : modelData.due_date < w.today ? "Late" : modelData.due_date === w.today ? "Today" : Qt.formatDate(new Date(modelData.due_date + "T12:00"), "ddd")
                    color: modelData.due_date && modelData.due_date < w.today ? Theme.critical : Theme.textSecondary }
            MouseArea { anchors.fill: parent; enabled: !w.editing; onClicked: { if (row.done) return; row.done = true; Api.patch("/tasks/" + modelData.id, { done: true }, function() { w.load() }) } }
        }
        Column { visible: w.tasks.length === 0; anchors.centerIn: parent; spacing: Theme.s1
            Icon { name: "check"; size: 28; anchors.horizontalCenter: parent.horizontalCenter; opacity: 0.7 } CText { text: "All done"; secondary: true } }
    }
}
