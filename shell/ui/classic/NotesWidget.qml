import QtQuick
import "../../design"
import "../../client"

WidgetFrame {
    id: w
    title: "Notes"
    icon: "notes"
    property var notes: []
    function load() { Api.get("/notes", function(ok, d) { if (ok) w.notes = d }) }
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.note") === 0) w.load() } }
    Column {
        width: parent.width
        spacing: Theme.s3
        Repeater {
            model: w.notes.slice(0, 3)
            Column {
                width: parent.width
                CText { text: (modelData.pinned ? "· " : "") + (modelData.title || modelData.body.split("\n")[0]); width: parent.width }
                CText { text: modelData.title ? modelData.body.split("\n")[0] : ""; visible: text !== ""
                        role: "small"; secondary: true; width: parent.width }
            }
        }
        CText { visible: w.notes.length === 0; text: "No notes yet"; secondary: true }
    }
}
