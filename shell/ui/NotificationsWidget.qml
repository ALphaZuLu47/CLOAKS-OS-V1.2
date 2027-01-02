import QtQuick
import "../design"
import "../client"

WidgetFrame {
    id: w
    title: "Notifications"
    note: items.length ? items.length : ""
    property var items: []
    action: CButton { visible: w.items.length > 0 && Api.can("notify:read"); height: 32; kind: "quiet"; text: "Clear all"; onClicked: Api.post("/notifications/dismiss-all", {}, function() { w.load() }) }
    function load() { Api.get("/notifications", function(ok, d) { if (ok) w.items = d }) }
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("notify.") === 0) w.load() } }
    Column {
        width: parent.width; spacing: Theme.s1
        Repeater { model: w.items.slice(0, Math.max(1, Math.floor((w.height - 60) / 44)))
            Rectangle { width: parent.width; height: 40; radius: Theme.radiusTile; color: Theme.tile
                Rectangle { x: 12; width: 8; height: 8; radius: 4; anchors.verticalCenter: parent.verticalCenter; color: modelData.priority === "high" ? Theme.critical : Theme.hueFor(modelData.source || modelData.title) }
                CText { anchors.left: parent.left; anchors.leftMargin: 30; anchors.right: parent.right; anchors.rightMargin: 46; anchors.verticalCenter: parent.verticalCenter; text: modelData.title }
                IconButton { anchors.right: parent.right; width: 40; height: 40; icon: "close"; opacity: 0.6; enabled: !w.editing; onClicked: Api.post("/notifications/" + modelData.id + "/dismiss", {}, function() { w.load() }) } } }
        CText { visible: w.items.length === 0; text: "You're all caught up"; secondary: true }
    }
}
