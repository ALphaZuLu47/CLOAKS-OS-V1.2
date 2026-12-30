import QtQuick

Rectangle {
    id: b
    property string icon: ""
    property bool filled: false
    signal clicked()
    width: Theme.touchTarget
    height: Theme.touchTarget
    radius: width / 2
    color: area.pressed || (hov.hovered && Input.pointerMode) ? Theme.pressed : filled ? (Theme.vivid ? Theme.tile : Theme.raised) : "transparent"
    activeFocusOnTab: visible && enabled
    Keys.onReturnPressed: b.clicked()
    Keys.onEnterPressed: b.clicked()
    Keys.onSpacePressed: b.clicked()
    FocusRing { visible: b.activeFocus && Input.keyNav }
    HoverHandler { id: hov }
    Behavior on color { ColorAnimation { duration: Theme.quick } }
    Icon { anchors.centerIn: parent; name: b.icon }
    MouseArea { id: area; anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: b.clicked() }
}
