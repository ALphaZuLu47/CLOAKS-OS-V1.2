import QtQuick

Rectangle {
    id: t
    property string message: ""
    function show(msg) { message = msg; opacity = 1; timer.restart() }
    z: 100
    anchors.horizontalCenter: parent.horizontalCenter
    anchors.bottom: parent.bottom
    anchors.bottomMargin: 120
    width: Math.min(label.implicitWidth + Theme.s5 * 2, parent.width - 64)
    height: 52
    radius: 26
    color: Theme.raised
    border.color: Theme.divider
    opacity: 0
    visible: opacity > 0
    Behavior on opacity { NumberAnimation { duration: Theme.panel } }
    CText { id: label; anchors.centerIn: parent; text: t.message; width: Math.min(implicitWidth, t.width - 32) }
    Timer { id: timer; interval: 3500; onTriggered: t.opacity = 0 }
}
