import QtQuick
import "../design"

// A launcher entry: the app's icon (themed for CLOAK apps, official for others) and its name.
Item {
    id: t
    property string name: ""
    property string appId: ""
    property bool official: false
    signal clicked()
    width: 160; height: 136
    AppIcon {
        id: sq
        size: 88; appId: t.appId; official: t.official; label: t.name
        anchors.horizontalCenter: parent.horizontalCenter
        scale: area.pressed ? 0.92 : 1
        Behavior on scale { NumberAnimation { duration: Theme.quick } }
    }
    CText { text: t.name; anchors.top: sq.bottom; anchors.topMargin: Theme.s2; width: parent.width
            horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight }
    MouseArea { id: area; anchors.fill: parent; onClicked: t.clicked() }
}
