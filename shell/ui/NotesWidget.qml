import QtQuick
import "../design"
import "../client"

// Notes as little coloured cards
WidgetFrame {
    id: w
    title: "Notes"
    property var notes: []
    function load() { Api.get("/notes", function(ok, d) { if (ok) w.notes = d }) }
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.note") === 0) w.load() } }
    readonly property int across: Math.max(1, Math.round(width / 190))
    readonly property int down: Math.max(1, Math.floor((height - 60) / 120))
    Grid { id: g; anchors.fill: parent; columns: w.across; spacing: Theme.s2
        Repeater { model: w.notes.slice(0, w.across * w.down)
            Rectangle {
                readonly property color c: Theme.hueFor(modelData.title || modelData.body)
                width: (g.width - Theme.s2 * (w.across - 1)) / w.across; height: (g.height - Theme.s2 * (w.down - 1)) / Math.min(w.down, Math.max(1, Math.ceil(w.notes.length / w.across))); radius: Theme.radiusTile
                color: Theme.mix(Theme.raised, c, 0.24)
                Column { anchors.fill: parent; anchors.margins: Theme.s3; spacing: 3; clip: true
                    CText { text: modelData.title || modelData.body.split("\n")[0]; width: parent.width; font.weight: Font.DemiBold; color: Theme.mix(parent.parent.c, Theme.textPrimary, 0.55) }
                    CText { text: modelData.title ? modelData.body : ""; visible: text !== ""; font.pixelSize: Theme.sizeSmall + 1; width: parent.width; wrapMode: Text.WordWrap; maximumLineCount: 5; lineHeight: 1.15 } }
                Icon { visible: !!modelData.pinned; name: "pin"; size: 14; opacity: 0.6; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 8 } } } }
    CText { visible: w.notes.length === 0; text: "No notes yet. Tap to write one."; secondary: true; width: parent.width; wrapMode: Text.WordWrap }
}
