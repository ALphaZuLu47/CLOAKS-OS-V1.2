import QtQuick

// A picture with rounded corners, without needing a graphics chip: four card-coloured corners over the image.
Item {
    id: p
    property alias source: img.source
    property alias status: img.status
    property alias cache: img.cache
    property int radius: Theme.radiusTile
    property color behind: Theme.cardColor       // what the corners show
    property bool shade: false                   // darker top and bottom, for words on the picture
    Rectangle { anchors.fill: parent; radius: p.radius; color: Theme.tile }
    Image { id: img; anchors.fill: parent; fillMode: Image.PreserveAspectCrop; asynchronous: true; smooth: true; sourceSize.width: Math.max(1, p.width) * 1.5 }
    Rectangle { visible: p.shade && img.status === Image.Ready; anchors.fill: parent
                gradient: Gradient { GradientStop { position: 0; color: "#99000000" } GradientStop { position: 0.45; color: "#11000000" } GradientStop { position: 1; color: "#77000000" } } }
    Canvas {
        id: cut
        anchors.fill: parent; visible: img.status === Image.Ready && p.radius > 0
        onPaint: {
            var c = getContext("2d"), w = width, h = height, r = p.radius
            c.reset(); c.fillStyle = Qt.rgba(p.behind.r, p.behind.g, p.behind.b, 1)
            for (var i = 0; i < 4; i++) {
                c.save(); c.translate(i % 2 ? w : 0, i > 1 ? h : 0); c.scale(i % 2 ? -1 : 1, i > 1 ? -1 : 1)
                c.beginPath(); c.moveTo(-1, -1); c.lineTo(r, -1); c.lineTo(r, 0); c.arc(r, r, r, -Math.PI / 2, Math.PI, true); c.lineTo(-1, r); c.closePath(); c.fill(); c.restore()
            }
        }
        onWidthChanged: requestPaint(); onHeightChanged: requestPaint()
        Connections { target: p; function onBehindChanged() { cut.requestPaint() } function onRadiusChanged() { cut.requestPaint() } }
    }
}
