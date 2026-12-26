import QtQuick
import QtQuick.Controls.Basic
import "../design"
import "../client"

// CLOAK AI, text conversation. Voice arrives in Milestone 3.
Sheet {
    id: s
    sheetHeight: parent ? parent.height * 0.8 : 600
    property var messages: []   // {from: "user"|"cloak", text, confirm?}
    property bool thinking: false

    function send(text) {
        text = text.trim()
        if (!text || thinking) return
        messages = messages.concat([{ from: "user", text: text }])
        thinking = true
        Api.post("/assistant/message", { text: text }, function(ok, d) {
            thinking = false
            var m = ok ? { from: "cloak", text: d.reply, confirm: d.confirm, source: d.source, by: d.answered_by || "" }
                       : { from: "cloak", text: d.detail || "Something went wrong.", source: "error" }
            s.messages = s.messages.concat([m])
        })
    }
    function answer(index, approve) {
        var m = messages[index]
        Api.post("/assistant/confirm/" + m.confirm.pending_id, { approve: approve }, function(ok, d) {
            var copy = s.messages.slice(); copy[index] = Object.assign({}, m, { confirm: null }); s.messages = copy
            s.messages = s.messages.concat([{ from: "cloak", text: ok ? d.reply : d.detail }])
        })
    }

    Column {
        anchors.fill: parent
        spacing: Theme.s4
        Row { spacing: Theme.s3; width: parent.width
            Icon { name: "assistant"; size: 28; anchors.verticalCenter: parent.verticalCenter }
            CText { text: "CLOAK"; role: "heading"; anchors.verticalCenter: parent.verticalCenter }
            Item { width: parent.width - 330; height: 1 }
            CButton { text: "New conversation"; kind: "quiet"
                      onClicked: { Api.del("/assistant/history"); s.messages = [] } } }
        ListView {
            id: list
            width: parent.width; height: parent.height - 160
            clip: true; spacing: Theme.s3
            model: s.messages
            onCountChanged: positionViewAtEnd()
            header: Column {
                visible: s.messages.length === 0; width: list.width; spacing: Theme.s3; topPadding: Theme.s5
                CText { text: "Try saying"; secondary: true }
                Flow { width: parent.width; spacing: Theme.s2
                    Repeater { model: ["What's on my calendar today?", "Set a timer for 10 minutes", "Remind me to call the plumber",
                                       "What's the weather like?", "Take a note: spare key is with Sam"]
                        CButton { text: modelData; onClicked: s.send(modelData) } } }
            }
            delegate: Item {
                width: list.width
                height: bubble.height + (modelData.confirm ? 60 : 0) + (by.visible ? by.height + 4 : 0)
                Rectangle {
                    id: bubble
                    anchors.right: modelData.from === "user" ? parent.right : undefined
                    width: Math.min(txt.implicitWidth + Theme.s5 * 2, list.width * 0.75)
                    height: txt.height + Theme.s4 * 2
                    radius: Theme.radiusCard
                    color: modelData.from === "user" ? Theme.raised : "transparent"
                    border.color: modelData.from === "user" ? "transparent" : Theme.divider
                    CText { id: txt; x: Theme.s5; y: Theme.s4; width: Math.min(implicitWidth, list.width * 0.75 - Theme.s5 * 2)
                            text: modelData.text; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                }
                CText { id: by; visible: !!modelData.by && !modelData.confirm; anchors.top: bubble.bottom; anchors.topMargin: 4; x: Theme.s5
                        text: modelData.by || ""; role: "small"; muted: true }
                Row { visible: !!modelData.confirm; anchors.top: bubble.bottom; anchors.topMargin: Theme.s2; spacing: Theme.s2
                    CButton { text: modelData.confirm ? modelData.confirm.summary : ""; kind: "danger"; onClicked: s.answer(index, true) }
                    CButton { text: "Keep it"; onClicked: s.answer(index, false) } }
            }
            footer: CText { visible: s.thinking; text: "…"; role: "title"; topPadding: Theme.s2 }
        }
        Row {
            width: parent.width; spacing: Theme.s3
            Field { id: input; width: parent.width - sendBtn.width - Theme.s3; placeholderText: "Ask CLOAK anything"
                    onAccepted: { s.send(text); text = "" } }
            CButton { id: sendBtn; icon: "send"; kind: "primary"; enabled: input.text.trim() !== "" && !s.thinking
                      onClicked: { s.send(input.text); input.text = "" } }
        }
    }
}
