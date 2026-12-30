import QtQuick
import "../design"

Item {
    id: h
    property string title: ""
    property string subtitle: ""
    property string app: ""             // shows that app's icon by the title
    default property alias actions: act.data
    signal back()
    height: 72
    width: parent ? parent.width : 0
    IconButton { id: backBtn; icon: "back"; filled: Theme.vivid; anchors.verticalCenter: parent.verticalCenter; onClicked: h.back() }
    AppIcon { id: ico; visible: Theme.vivid && h.app !== ""; appId: h.app; size: 48; anchors.left: backBtn.right; anchors.leftMargin: Theme.s4; anchors.verticalCenter: parent.verticalCenter }
    Column {
        anchors.left: ico.visible ? ico.right : backBtn.right; anchors.leftMargin: Theme.vivid ? Theme.s3 + 2 : Theme.s3
        anchors.verticalCenter: parent.verticalCenter
        CText { text: h.title; role: "title" }
        CText { text: h.subtitle; role: "small"; font.pixelSize: Theme.vivid ? Theme.sizeSmall + 1 : Theme.sizeSmall; secondary: true; visible: h.subtitle !== "" }
    }
    Row {
        id: act
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.s2
    }
}
