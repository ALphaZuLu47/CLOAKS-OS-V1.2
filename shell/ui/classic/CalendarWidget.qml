import QtQuick
import "../../design"
import "../../client"

WidgetFrame {
    id: w
    title: "Today"
    icon: "calendar"
    property var events: []
    function load() { Api.get("/events", function(ok, d) { if (ok) w.events = d }) }
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.event") === 0) w.load() } }
    Column {
        width: parent.width
        spacing: Theme.s3
        Repeater {
            model: w.events.slice(0, 4)
            Row {
                spacing: Theme.s3
                width: parent.width
                Rectangle { width: 3; height: 36; radius: 1.5; color: Theme.accent }
                Column {
                    width: parent.width - 16
                    CText { text: modelData.title; width: parent.width }
                    CText { text: modelData.all_day ? "All day" : Api.fmtTime(modelData.starts_at) + " – " + Api.fmtTime(modelData.ends_at)
                            role: "small"; secondary: true }
                }
            }
        }
        CText { visible: w.events.length === 0; text: "Nothing scheduled"; secondary: true }
        CText { visible: w.events.length > 4; text: "+" + (w.events.length - 4) + " more"; role: "small"; muted: true }
    }
}
