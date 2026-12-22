import QtQuick
import "../design"
import "../client"

Item {
    id: p
    signal back()
    property var tasks: []
    function load() { Api.get("/tasks", function(ok, d) { if (ok) p.tasks = d }) }
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.task") === 0) p.load() } }
    Rectangle { anchors.fill: parent; color: Theme.background }
    Column {
        anchors.fill: parent; anchors.margins: Theme.s6; anchors.topMargin: Theme.s3
        spacing: Theme.s4
        PageHeader { title: "Tasks"; subtitle: p.tasks.filter(function(t) { return !t.done }).length + " open"; onBack: p.back() }
        Row {
            width: parent.width; spacing: Theme.s3
            Field { id: entry; width: parent.width - addBtn.width - Theme.s3; placeholderText: "Add a task"
                    onAccepted: addBtn.clicked() }
            CButton { id: addBtn; icon: "plus"; text: "Add"; kind: "primary"; enabled: entry.text.trim() !== ""
                onClicked: Api.post("/tasks", { title: entry.text }, function(ok) { if (ok) { entry.text = ""; p.load() } }) }
        }
        ListView {
            width: parent.width; height: parent.height - 160; clip: true; spacing: Theme.s1
            model: p.tasks
            delegate: Rectangle {
                width: ListView.view.width; height: 60; radius: Theme.radiusControl; color: Theme.card
                Rectangle { id: box; x: Theme.s4; anchors.verticalCenter: parent.verticalCenter
                    width: 26; height: 26; radius: 8
                    color: modelData.done ? Theme.accent : "transparent"
                    border.color: modelData.done ? Theme.accent : Theme.textSecondary; border.width: 1.5
                    Icon { anchors.centerIn: parent; name: "check"; onAccent: true; size: 18; visible: modelData.done }
                    MouseArea { anchors.fill: parent; anchors.margins: -12
                        onClicked: Api.patch("/tasks/" + modelData.id, { done: !modelData.done }, function() { p.load() }) } }
                CText { text: modelData.title; anchors.left: box.right; anchors.leftMargin: Theme.s4
                        anchors.right: due.left; anchors.rightMargin: Theme.s3; anchors.verticalCenter: parent.verticalCenter
                        muted: modelData.done; font.strikeout: modelData.done }
                CText { id: due; text: modelData.due_date ? Qt.formatDate(new Date(modelData.due_date + "T00:00"), "d MMM") : ""
                        role: "small"; secondary: true; anchors.right: del.left; anchors.rightMargin: Theme.s2
                        anchors.verticalCenter: parent.verticalCenter }
                IconButton { id: del; icon: "trash"; anchors.right: parent.right; anchors.rightMargin: Theme.s2
                             anchors.verticalCenter: parent.verticalCenter
                             onClicked: Api.del("/tasks/" + modelData.id, function() { p.load() }) }
            }
            CText { visible: p.tasks.length === 0; anchors.centerIn: parent; text: "No tasks. Add one above."; secondary: true }
        }
    }
}
