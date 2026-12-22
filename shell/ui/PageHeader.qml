import QtQuick
import "../design"

Item {
    id: h
    property string title: ""
    property string subtitle: ""
    default property alias actions: act.data
    signal back()
    height: 72
    width: parent ? parent.width : 0
    IconButton { id: backBtn; icon: "back"; anchors.verticalCenter: parent.verticalCenter; onClicked: h.back() }
    Column {
        anchors.left: backBtn.right; anchors.leftMargin: Theme.s3
        anchors.verticalCenter: parent.verticalCenter
        CText { text: h.title; role: "title" }
        CText { text: h.subtitle; role: "small"; secondary: true; visible: h.subtitle !== "" }
    }
    Row {
        id: act
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.s2
    }
}
