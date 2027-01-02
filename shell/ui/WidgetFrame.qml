import QtQuick
import "../design"

// The card every dashboard widget sits in. In edit mode it shows the arrows, the size-and-look button and remove;
// holding it anywhere else picks it up (Home.qml).
Card {
    id: f
    property string title: ""
    property string note: ""                    // a few words after the title
    property string icon: ""
    property bool editing: false
    property bool lifted: false                 // being carried by a finger
    property string look: ""                    // "" its own, "card" plain, "clear" see-through, "tint" coloured; some widgets have more
    property color own: Theme.hueFor(title || "widget")
    property alias controls: tools
    base: look === "clear" ? Theme.fade(Theme.background, Theme.walled ? 0.2 : 0) : look === "tint" ? Theme.mix(Theme.cardColor, own, Theme.mode === "dark" ? 0.3 : 0.24) : Theme.cardColor
    bare: look === "clear"
    property bool dressed: f.wash !== null      // on a coloured background: white words
    default property alias body: area.data
    property alias action: act.data             // small controls at the right of the title
    signal removeRequested()
    signal resizeRequested()
    signal moveRequested(int dir)
    padding: Theme.s4 + 2
    Row {
        id: head
        spacing: Theme.s2
        visible: f.title !== ""
        height: visible ? Math.max(26, act.childrenRect.height) : 0
        width: parent.width - act.childrenRect.width
        CText { text: Theme.headerCaps ? f.title.toUpperCase() : f.title
                role: "small"; font.letterSpacing: Theme.headerCaps ? (Theme.corners ? 2.4 : 1.2) : 0; font.weight: Font.DemiBold
                font.pixelSize: Theme.headerCaps ? Theme.sizeSmall : Theme.sizeSmall + 2; color: f.dressed ? "#FFFFFF" : Theme.textPrimary
                anchors.verticalCenter: parent.verticalCenter }
        CText { text: f.note; visible: text !== ""; role: "small"; color: f.dressed ? "#D9FFFFFF" : Theme.textSecondary; anchors.verticalCenter: parent.verticalCenter }
    }
    Item { id: act; anchors.right: parent.right; width: childrenRect.width; height: head.height; visible: !f.editing }
    Rectangle {   // rule under the title (luxe, terminal)
        visible: Theme.headerRule && f.title !== ""
        anchors.top: head.bottom; anchors.topMargin: Theme.s1; width: parent.width; height: 1; color: Theme.borderColor
    }
    Item {
        id: area
        clip: true
        anchors.top: f.title !== "" ? head.bottom : parent.top
        anchors.topMargin: f.title !== "" ? (Theme.headerRule ? Theme.s3 : Theme.s2) : 0
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
    }
    Rectangle { visible: f.editing; anchors.fill: parent; anchors.margins: -f.padding; radius: Theme.radiusCard; z: 9
                color: Theme.fade(Theme.background, f.lifted ? 0 : 0.42); border.color: Theme.accent; border.width: f.lifted ? 2 : 1
                MouseArea { anchors.fill: parent } }
    Row {
        id: tools
        visible: f.editing && !f.lifted
        anchors.centerIn: parent
        spacing: Theme.s1
        z: 10
        IconButton { icon: "back"; filled: true; onClicked: f.moveRequested(-1) }
        IconButton { icon: "forward"; filled: true; onClicked: f.moveRequested(1) }
        IconButton { icon: "resize"; filled: true; onClicked: f.resizeRequested() }
        IconButton { icon: "close"; filled: true; onClicked: f.removeRequested() }
    }
}
