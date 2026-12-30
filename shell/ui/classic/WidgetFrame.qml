import QtQuick
import "../../design"

// The card every dashboard widget sits in. In edit mode it shows remove/resize controls.
Card {
    id: f
    property string title: ""
    property string icon: ""
    property bool editing: false
    default property alias body: area.data
    signal removeRequested()
    signal resizeRequested()
    signal moveRequested(int dir)
    padding: Theme.s5
    Row {
        id: head
        spacing: Theme.s2
        visible: f.title !== ""
        Icon { name: f.icon; size: 18; opacity: 0.7; anchors.verticalCenter: parent.verticalCenter; visible: f.icon !== "" }
        CText { text: Theme.headerCaps ? f.title.toUpperCase() : f.title
                role: "small"; secondary: Theme.headerCaps; font.letterSpacing: Theme.headerCaps ? (Theme.corners ? 2.4 : 1.2) : 0
                font.pixelSize: Theme.headerCaps ? Theme.sizeSmall : Theme.sizeSmall + 2
                anchors.verticalCenter: parent.verticalCenter }
    }
    Rectangle {   // rule under the title (luxe, terminal)
        visible: Theme.headerRule && f.title !== ""
        anchors.top: head.bottom; anchors.topMargin: Theme.s2; width: parent.width; height: 1; color: Theme.borderColor
    }
    Item {
        id: area
        clip: true
        anchors.top: f.title !== "" ? head.bottom : parent.top
        anchors.topMargin: f.title !== "" ? (Theme.headerRule ? Theme.s4 + 2 : Theme.s3) : 0
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
    }
    Row {
        visible: f.editing
        anchors.right: parent.right; anchors.top: parent.top
        anchors.margins: -Theme.s3
        spacing: Theme.s1
        z: 10
        IconButton { icon: "back"; filled: true; onClicked: f.moveRequested(-1) }
        IconButton { icon: "forward"; filled: true; onClicked: f.moveRequested(1) }
        IconButton { icon: "resize"; filled: true; onClicked: f.resizeRequested() }
        IconButton { icon: "close"; filled: true; onClicked: f.removeRequested() }
    }
    Rectangle { visible: f.editing; anchors.fill: parent; anchors.margins: -f.padding; radius: Theme.radiusCard
                color: "transparent"; border.color: Theme.accent; border.width: 1; opacity: 0.5 }
}
