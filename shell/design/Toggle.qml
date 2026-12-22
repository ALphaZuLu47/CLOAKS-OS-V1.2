import QtQuick

Rectangle {
    id: t
    property bool checked: false
    signal toggled(bool value)
    width: 52; height: 32; radius: 16
    color: checked ? Theme.accent : Theme.divider
    Behavior on color { ColorAnimation { duration: Theme.quick } }
    Rectangle {
        width: 26; height: 26; radius: 13
        y: 3
        x: t.checked ? t.width - width - 3 : 3
        color: t.checked ? Theme.background : Theme.textSecondary
        Behavior on x { NumberAnimation { duration: Theme.quick; easing.type: Easing.OutCubic } }
    }
    MouseArea {
        anchors.fill: parent; anchors.margins: -8
        cursorShape: Qt.PointingHandCursor
        onClicked: { t.checked = !t.checked; t.toggled(t.checked) }
    }
    activeFocusOnTab: visible && enabled
    Keys.onSpacePressed: { t.checked = !t.checked; t.toggled(t.checked) }
    Keys.onReturnPressed: { t.checked = !t.checked; t.toggled(t.checked) }
    FocusRing { visible: t.activeFocus && Input.keyNav }
}
