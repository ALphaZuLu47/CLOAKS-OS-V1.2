import QtQuick
import "../../design"
import "../../client"

WidgetFrame {
    id: w
    title: "Notifications"
    icon: "bell"
    property var items: []
    function load() { Api.get("/notifications", function(ok, d) { if (ok) w.items = d }) }
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("notify.") === 0) w.load() } }
    Column {
        width: parent.width
        spacing: Theme.s2
        Repeater {
            model: w.items.slice(0, 3)
            CText { text: modelData.title; width: parent.width
                    color: modelData.priority === "high" ? Theme.textPrimary : Theme.textSecondary }
        }
        CText { visible: w.items.length === 0; text: "You're all caught up"; secondary: true }
    }
}
