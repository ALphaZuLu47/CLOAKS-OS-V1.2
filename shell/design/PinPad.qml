import QtQuick

// Numeric PIN entry with dots. Emits `submitted(pin)` when Enter is tapped.
Column {
    id: pad
    property string pin: ""
    property int maxLength: 8
    property string error: ""
    signal submitted(string pin)
    function reset() { pin = "" }
    function press(k) {
        error = ""
        if (k === "⌫") pin = pin.slice(0, -1)
        else if (k === "OK") { if (pin.length >= 4) submitted(pin) }
        else if (pin.length < maxLength) pin += k
    }
    // A physical keyboard types the PIN: digits (top row or number pad), Backspace, Enter
    focus: true
    Component.onCompleted: forceActiveFocus()
    Keys.onPressed: (e) => {
        if (e.text.length === 1 && e.text >= "0" && e.text <= "9") { press(e.text); e.accepted = true }
        else if (e.key === Qt.Key_Backspace) { press("⌫"); e.accepted = true }
        else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) { press("OK"); e.accepted = true }
    }
    spacing: Theme.s5
    Row {
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: Theme.s3
        height: 16
        Repeater {
            model: Math.max(4, pad.pin.length)
            Rectangle { width: 14; height: 14; radius: 7
                        color: index < pad.pin.length ? Theme.textPrimary : "transparent"
                        border.color: Theme.textMuted; border.width: index < pad.pin.length ? 0 : 1.5 }
        }
    }
    CText { text: pad.error; color: Theme.critical; role: "small"; height: 16
            anchors.horizontalCenter: parent.horizontalCenter }
    Grid {
        anchors.horizontalCenter: parent.horizontalCenter
        columns: 3; spacing: Theme.s3
        Repeater {
            model: ["1","2","3","4","5","6","7","8","9","⌫","0","OK"]
            Rectangle {
                width: 84; height: 64; radius: Theme.radiusControl
                color: key.pressed ? Theme.pressed : modelData === "OK" ? Theme.accent : Theme.raised
                opacity: modelData === "OK" && pad.pin.length < 4 ? 0.4 : 1
                CText { anchors.centerIn: parent; text: modelData; role: "heading"
                        color: modelData === "OK" ? Theme.textOnAccent : Theme.textPrimary }
                MouseArea {
                    id: key
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: { pad.press(modelData); pad.forceActiveFocus() }
                }
            }
        }
    }
}
