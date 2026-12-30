import QtQuick
import "../../design"
import "../../client"

Item {
    id: bar
    signal bellClicked()
    signal editClicked()
    signal mediaClicked()
    property bool editing: false
    height: 56
    property date now: new Date()
    property bool online: false
    property int unread: 0
    Timer { interval: 1000; running: true; repeat: true; onTriggered: bar.now = new Date() }
    function poll() {
        Api.get("/system/status", function(ok, d) { if (ok) bar.online = d.network.available ? d.network.value.online : true })
        Api.get("/notifications", function(ok, d) { if (ok) bar.unread = d.length })
    }
    Timer { interval: 30000; running: true; repeat: true; triggeredOnStart: true; onTriggered: bar.poll() }
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("notify.") === 0) bar.poll() } }

    Row {
        anchors.left: parent.left; anchors.leftMargin: Theme.s6
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.s2
        Icon { name: "logo"; size: 20; anchors.verticalCenter: parent.verticalCenter; opacity: 0.8 }
        CText { text: "CLOAK"; role: "small"; font.letterSpacing: 3; secondary: true; anchors.verticalCenter: parent.verticalCenter }
    }
    Row {
        anchors.right: parent.right; anchors.rightMargin: Theme.s6
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.s4
        CText { visible: !Api.reachable; text: "Services starting…"; role: "small"; color: Theme.warning
                anchors.verticalCenter: parent.verticalCenter }
        // Mini player: what's playing anywhere on the device
        Rectangle {
            visible: Media.current !== null
            anchors.verticalCenter: parent.verticalCenter
            height: 40; radius: 20; color: Theme.raised
            width: Math.min(420, mini.implicitWidth + 24)
            Row { id: mini; anchors.verticalCenter: parent.verticalCenter; x: 14; spacing: Theme.s2
                Icon { name: "music"; size: 18; anchors.verticalCenter: parent.verticalCenter }
                CText { text: Media.current ? Media.current.title + (Media.current.artist ? " · " + Media.current.artist : "") : ""
                        width: Math.min(implicitWidth, 300); anchors.verticalCenter: parent.verticalCenter }
                IconButton { width: 32; height: 32; icon: Media.playing ? "pause" : "play"; onClicked: Media.control("toggle") } }
            MouseArea { anchors.fill: parent; anchors.rightMargin: 40; onClicked: bar.mediaClicked() }
        }
        IconButton { icon: bar.editing ? "check" : "edit"; width: 40; height: 40; anchors.verticalCenter: parent.verticalCenter; onClicked: bar.editClicked() }
        Icon { name: bar.online ? "wifi" : "wifi-off"; size: 20; opacity: bar.online ? 0.8 : 0.5
               anchors.verticalCenter: parent.verticalCenter }
        Item {
            width: 40; height: 40; anchors.verticalCenter: parent.verticalCenter; objectName: "bell"
            Icon { name: "bell"; size: 22; anchors.centerIn: parent; opacity: 0.8 }
            Rectangle { visible: bar.unread > 0; width: Math.max(18, num.implicitWidth + 8); height: 18; radius: 9; color: Theme.accent
                        anchors.right: parent.right; anchors.top: parent.top
                        CText { id: num; anchors.centerIn: parent; text: bar.unread > 99 ? "99+" : bar.unread; color: Theme.textOnAccent; font.pixelSize: 11; font.weight: Font.Medium } }
            MouseArea { anchors.fill: parent; anchors.margins: -6; cursorShape: Qt.PointingHandCursor; onClicked: bar.bellClicked() }
        }
        CText { text: Api.fmtTime(bar.now); anchors.verticalCenter: parent.verticalCenter }
    }
}
