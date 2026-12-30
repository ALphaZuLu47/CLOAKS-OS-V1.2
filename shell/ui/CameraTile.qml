import QtQuick
import "../design"
import "../client"

// The latest picture from a camera, refreshed while it is on screen
Item {
    id: c
    property var camera
    property int every: 3000
    property bool running: visible
    property color behind: Theme.cardColor
    signal clicked()
    property int turn: 0
    property bool ok: false
    readonly property string url: Api.base + "/live/cameras/" + camera.id + "/frame?token=" + encodeURIComponent(Api.token)
    // Two pictures take turns, so the old one stays until the new one is ready
    Repeater { model: 2
        Pic { id: pic; anchors.fill: parent; behind: c.behind; cache: false; shade: true; z: c.turn % 2 === index ? 0 : 1; visible: status === Image.Ready || index === 0
              source: c.running && c.turn % 2 === index ? c.url + "&n=" + c.turn : c.running ? source : ""
              onStatusChanged: if (status === Image.Ready && c.turn % 2 === index) { c.ok = true; z = 2 } } }
    Timer { interval: c.every; running: c.running; repeat: true; onTriggered: c.turn += 1 }
    Column { x: Theme.s3; y: Theme.s2; z: 5; width: parent.width - 24; spacing: -2
        CText { text: c.camera.name; color: "#FFFFFF"; font.weight: Font.DemiBold; width: parent.width }
        CText { text: c.camera.problem || (c.ok ? "Live" : "Getting the picture…"); color: "#E6FFFFFF"; font.pixelSize: Theme.sizeSmall + 1; width: parent.width } }
    MouseArea { anchors.fill: parent; z: 6; cursorShape: Qt.PointingHandCursor; onClicked: c.clicked() }
}
