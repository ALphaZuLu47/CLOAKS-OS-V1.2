import QtQuick

// A bottom sheet over a dimmed backdrop. Tap outside or call close() to dismiss.
Item {
    id: sheet
    property bool opened: false
    property real sheetHeight: parent ? parent.height * 0.72 : 500
    property real sheetWidth: 960
    default property alias content: body.data
    signal closed()
    anchors.fill: parent
    visible: opened || slide.running
    z: 50
    function open() { opened = true }
    function close() { opened = false; closed() }

    Rectangle {
        anchors.fill: parent
        color: "#000000"
        opacity: sheet.opened ? 0.55 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.panel } }
        MouseArea { anchors.fill: parent; onClicked: sheet.close() }
    }
    Rectangle {
        id: panel
        width: Math.min(parent.width - Theme.s6 * 2, sheet.sheetWidth)
        height: sheet.sheetHeight
        anchors.horizontalCenter: parent.horizontalCenter
        y: sheet.opened ? parent.height - height : parent.height
        Behavior on y { NumberAnimation { id: slide; duration: Theme.panel; easing.type: Easing.OutCubic } }
        color: Theme.card
        radius: Theme.radiusCard
        MouseArea { anchors.fill: parent }  // swallow taps so they don't close the sheet
        Rectangle { width: 40; height: 4; radius: 2; color: Theme.divider
                    anchors.horizontalCenter: parent.horizontalCenter; y: Theme.s3 }
        Item {
            id: body
            anchors.fill: parent
            anchors.margins: Theme.s5
            anchors.topMargin: Theme.s6
            anchors.bottomMargin: Theme.s5 + Theme.radiusCard
        }
    }
}
