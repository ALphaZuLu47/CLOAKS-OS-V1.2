import QtQuick
import QtQuick.Controls.Basic

TextField {
    id: f
    property bool multiline: false
    // For passwords, PINs and keys: hidden as dots, with an eye button to look at what was typed.
    property bool secret: false
    property bool shown: false
    echoMode: secret && !shown ? TextInput.Password : TextInput.Normal
    inputMethodHints: secret ? Qt.ImhSensitiveData | Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText : Qt.ImhNone
    onTextChanged: if (text === "") shown = false          // the next thing typed starts hidden
    onVisibleChanged: if (!visible) shown = false
    color: Theme.textPrimary
    placeholderTextColor: Theme.textMuted
    selectionColor: Theme.accent
    selectedTextColor: Theme.textOnAccent
    font.family: Theme.fontFamily
    font.pixelSize: Theme.sizeBody
    leftPadding: Theme.s4; rightPadding: secret ? Theme.touchTarget + Theme.s2 : Theme.s4
    implicitHeight: Theme.touchTarget + 4
    background: Rectangle {
        radius: Theme.radiusControl
        color: Theme.raised
        border.width: f.activeFocus ? 1 : 0
        border.color: Theme.focusRing
    }
    IconButton { visible: f.secret; enabled: visible; icon: f.shown ? "eye-off" : "eye"; objectName: "eye"
                 anchors.right: parent.right; anchors.rightMargin: 2; anchors.verticalCenter: parent.verticalCenter
                 Accessible.name: f.shown ? "Hide what I typed" : "Show what I typed"
                 onClicked: f.shown = !f.shown }
}
