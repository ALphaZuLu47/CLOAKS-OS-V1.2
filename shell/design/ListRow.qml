import QtQuick

// One row in a settings-style list: icon, title, optional detail, optional trailing item.
Rectangle {
    id: r
    property string icon: ""
    property string title: ""
    property string detail: ""
    property bool clickable: true
    property bool selected: false
    default property alias trailing: trail.data
    signal clicked()
    height: Math.max(Theme.touchTarget + 16, col.implicitHeight + 20)
    radius: Theme.radiusControl
    color: area.pressed ? Theme.pressed : selected || (r.clickable && hov.hovered && Input.pointerMode) ? Theme.raised : "transparent"
    activeFocusOnTab: r.clickable && visible
    Keys.onReturnPressed: if (r.clickable) r.clicked()
    Keys.onEnterPressed: if (r.clickable) r.clicked()
    Keys.onSpacePressed: if (r.clickable) r.clicked()
    FocusRing { visible: r.activeFocus && Input.keyNav }
    HoverHandler { id: hov; enabled: r.clickable }
    Behavior on color { ColorAnimation { duration: Theme.quick } }
    MouseArea { id: area; anchors.fill: parent; enabled: r.clickable; cursorShape: Qt.PointingHandCursor; onClicked: r.clicked() }
    Icon {
        id: ic
        visible: r.icon !== ""
        name: r.icon
        anchors.left: parent.left; anchors.leftMargin: Theme.s4
        anchors.verticalCenter: parent.verticalCenter
    }
    Column {
        id: col
        anchors.left: r.icon !== "" ? ic.right : parent.left
        anchors.leftMargin: Theme.s4
        anchors.right: trail.left; anchors.rightMargin: Theme.s3
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2
        CText { text: r.title; width: parent.width }
        CText { text: r.detail; role: "small"; secondary: true; visible: r.detail !== ""; width: parent.width }
    }
    Item {
        id: trail
        anchors.right: parent.right; anchors.rightMargin: Theme.s4
        anchors.verticalCenter: parent.verticalCenter
        width: childrenRect.width; height: childrenRect.height
    }
}
