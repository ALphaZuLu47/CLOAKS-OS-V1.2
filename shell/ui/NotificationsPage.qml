import QtQuick
import "../design"
import "../client"

Item {
    id: p
    signal back()
    property var items: []
    function load() { Api.get("/notifications", function(ok, d) { if (ok) p.items = d }) }
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("notify.") === 0) p.load() } }
    Rectangle { anchors.fill: parent; color: Theme.background }
    Column {
        anchors.fill: parent; anchors.margins: Theme.s6; anchors.topMargin: Theme.s3
        spacing: Theme.s4
        PageHeader { title: "Notifications"; onBack: p.back()
            CButton { text: "Clear all"; visible: p.items.length > 0; onClicked: Api.post("/notifications/dismiss-all", {}, function() { p.load() }) } }
        Repeater { model: p.items
            Card { width: parent.width; height: 76; padding: Theme.s4
                Column { anchors.verticalCenter: parent.verticalCenter
                    CText { text: modelData.title; font.weight: modelData.priority === "high" ? Font.Medium : Font.Normal }
                    CText { text: modelData.body || Qt.formatDateTime(new Date(modelData.created_at.replace(" ", "T")), "ddd h:mm AP"); role: "small"; secondary: true } }
                IconButton { icon: "close"; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                             onClicked: Api.post("/notifications/" + modelData.id + "/dismiss", {}, function() { p.load() }) } } }
        CText { visible: p.items.length === 0; text: "You're all caught up"; secondary: true }
    }
}
