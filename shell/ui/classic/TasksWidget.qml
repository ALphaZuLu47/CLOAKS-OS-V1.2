import QtQuick
import "../../design"
import "../../client"

WidgetFrame {
    id: w
    title: "Tasks"
    icon: "tasks"
    property var tasks: []
    readonly property int shown: Math.max(1, Math.floor((height - 98) / 34))
    function load() { Api.get("/tasks?include_done=false", function(ok, d) { if (ok) w.tasks = d }) }
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.task") === 0) w.load() } }
    Column {
        width: parent.width
        spacing: Theme.s1
        Repeater {
            model: w.tasks.slice(0, w.shown)
            Item {
                width: parent.width; height: 30
                Rectangle { id: box; width: 22; height: 22; radius: 7; color: "transparent"
                            border.color: Theme.textSecondary; border.width: 1.5
                            anchors.verticalCenter: parent.verticalCenter }
                CText { text: modelData.title; anchors.left: box.right; anchors.leftMargin: Theme.s3
                        anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter }
                MouseArea { anchors.fill: parent
                    onClicked: Api.patch("/tasks/" + modelData.id, { done: true }, function() { w.load() }) }
            }
        }
        CText { visible: w.tasks.length === 0; text: "All done"; secondary: true }
        CText { visible: w.tasks.length > w.shown; text: "+" + (w.tasks.length - w.shown) + " more"; role: "small"; muted: true }
    }
}
