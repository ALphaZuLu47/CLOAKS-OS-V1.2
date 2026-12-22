import QtQuick

// Outline around whatever the keyboard's Tab key has reached (shown only after Tab is used)
Rectangle {
    anchors.fill: parent
    anchors.margins: -4
    radius: parent.radius !== undefined ? parent.radius + 4 : 8
    color: "transparent"
    border.width: 2
    border.color: Theme.focusRing
    z: 10
}
