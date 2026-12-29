import QtQuick

// Numeric PIN entry with dots. Emits `submitted(pin)` when Enter is tapped.
Column {
    id: pad
    property string pin: ""
    property int maxLength: 8
    property string error: ""
    signal submitted(string pin)
    property bool shown: false             // digits instead of dots
    function reset() { pin = ""; shown = false }
    onVisibleChanged: if (!visible) shown = false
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
    Item {
        anchors.horizontalCenter: parent.horizontalCenter
        width: 276; height: 16
        Row {
            anchors.centerIn: parent
            spacing: Theme.s3
            Repeater {
                model: Math.max(4, pad.pin.length)
                Item { width: 14; height: 16
                    readonly property bool typed: index < pad.pin.length
                    Rectangle { visible: !(pad.shown && typed); y: 1; width: 14; height: 14; radius: 7
                                color: typed ? Theme.textPrimary : "transparent"
                                border.color: Theme.textMuted; border.width: typed ? 0 : 1.5 }
                    CText { visible: pad.shown && typed; anchors.centerIn: parent; role: "heading"; text: pad.pin.charAt(index) } }
            }
        }
        IconButton { objectName: "eye"; anchors.right: parent.right; anchors.rightMargin: -Theme.s4; anchors.verticalCenter: parent.verticalCenter
                     icon: pad.shown ? "eye-off" : "eye"; Accessible.name: pad.shown ? "Hide PIN" : "Show PIN"
                     onClicked: { pad.shown = !pad.shown; pad.forceActiveFocus() } }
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
