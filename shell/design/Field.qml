import QtQuick
import QtQuick.Controls.Basic

TextField {
    id: f
    property bool multiline: false
    color: Theme.textPrimary
    placeholderTextColor: Theme.textMuted
    selectionColor: Theme.accent
    selectedTextColor: Theme.textOnAccent
    font.family: Theme.fontFamily
    font.pixelSize: Theme.sizeBody
    leftPadding: Theme.s4; rightPadding: Theme.s4
    implicitHeight: Theme.touchTarget + 4
    background: Rectangle {
        radius: Theme.radiusControl
        color: Theme.raised
        border.width: f.activeFocus ? 1 : 0
        border.color: Theme.focusRing
    }
}
