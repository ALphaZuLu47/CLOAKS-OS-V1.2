import QtQuick
import QtQuick.Controls.Basic
import "../design"
import "../client"

Item {
    id: p
    signal back()
    property var notes: []
    property var current: null   // note being edited, or {} for a new one
    function load() { Api.get("/notes", function(ok, d) { if (ok) p.notes = d }) }
    Component.onCompleted: load()
    Rectangle { anchors.fill: parent; color: Theme.background }
    Item {
        anchors.fill: parent; anchors.margins: Theme.s6; anchors.topMargin: Theme.s3
        PageHeader { id: hdr; app: "cloak.notes"; title: "Notes"; onBack: p.back()
            CButton { text: "New note"; icon: "plus"; kind: "primary"
                      onClicked: { p.current = {}; title.text = ""; body.text = "" } } }
        // list
        ListView {
            id: list
            anchors.top: hdr.bottom; anchors.topMargin: Theme.s3; anchors.bottom: parent.bottom
            width: 380; clip: true; spacing: Theme.s2
            model: p.notes
            delegate: Card {
                id: tc
                readonly property color c: Theme.hueFor(modelData.title || modelData.body)
                readonly property bool sel: !!p.current && p.current.id === modelData.id
                width: list.width; height: 112; clickable: true; padding: Theme.s4; radius: Theme.radiusTile
                color: Theme.mix(Theme.card, c, sel ? 0.36 : 0.18)
                Icon { visible: !!modelData.pinned; name: "pin"; size: 16; opacity: 0.7; anchors.right: parent.right }
                onClicked: { p.current = modelData; title.text = modelData.title; body.text = modelData.body }
                Column { width: parent.width; spacing: Theme.s1
                    CText { text: modelData.title || "Untitled"; width: parent.width - 24; font.weight: Font.DemiBold; color: Theme.mix(tc.c, Theme.textPrimary, 0.6) }
                    CText { text: modelData.body.replace(/\n/g, " "); font.pixelSize: Theme.sizeSmall + 1; width: parent.width; wrapMode: Text.WordWrap; maximumLineCount: 2 } }
            }
            CText { visible: p.notes.length === 0; text: "No notes yet"; secondary: true; anchors.centerIn: parent }
        }
        // editor
        Card {
            anchors.left: list.right; anchors.leftMargin: Theme.s5; anchors.right: parent.right
            anchors.top: list.top; anchors.bottom: parent.bottom
            wash: p.current && p.current.id && !Theme.restrained && !Theme.hardShadow ? [Theme.mix(Theme.card, Theme.hueFor(p.current.title || p.current.body), 0.16), Theme.card] : null
            Column { visible: p.current === null; anchors.centerIn: parent; spacing: Theme.s3; Icon { name: "notes"; size: 44; opacity: 0.5; anchors.horizontalCenter: parent.horizontalCenter } CText { text: "Choose a note or start a new one"; secondary: true } }
            Column {
                visible: p.current !== null
                anchors.fill: parent; spacing: Theme.s3
                TextField { id: title; width: parent.width; placeholderText: "Title"; color: Theme.textPrimary
                    placeholderTextColor: Theme.textMuted; font.family: Theme.fontFamily; font.pixelSize: Theme.sizeTitle
                    font.weight: Font.DemiBold; leftPadding: 0
                    background: Item {} }
                ScrollView {
                    width: parent.width; height: parent.height - 140
                    TextArea { id: body; placeholderText: "Write something…"; wrapMode: TextEdit.Wrap
                        color: Theme.textPrimary; placeholderTextColor: Theme.textMuted
                        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody; leftPadding: 0
                        background: Item {} }
                }
                Row { spacing: Theme.s3
                    CButton { text: "Save"; kind: "primary"
                        onClicked: {
                            var done = function(ok, d) { if (ok) { p.current = d; p.load() } }
                            if (p.current && p.current.id) Api.patch("/notes/" + p.current.id, { title: title.text, body: body.text }, done)
                            else Api.post("/notes", { title: title.text, body: body.text }, done)
                        } }
                    CButton { visible: p.current && p.current.id; text: p.current && p.current.pinned ? "Unpin" : "Pin"; icon: "pin"
                        onClicked: Api.patch("/notes/" + p.current.id, { pinned: !p.current.pinned }, function(ok, d) { if (ok) { p.current = d; p.load() } }) }
                    CButton { visible: p.current && p.current.id; text: "Delete"; kind: "danger"
                        onClicked: Api.del("/notes/" + p.current.id, function() { p.current = null; p.load() }) }
                }
            }
        }
    }
}
