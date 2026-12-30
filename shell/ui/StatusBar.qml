import QtQuick
import "../design"
import "../client"

// Top of the home screen: what's playing, the weather, the time and whose CLOAK this is.
Item {
    id: bar
    signal bellClicked()
    signal editClicked()
    signal mediaClicked()
    signal appsClicked()
    signal weatherClicked()
    signal settingsClicked()
    property bool editing: false
    height: 68
    property date now: new Date()
    property bool online: true
    property int unread: 0
    Timer { interval: 1000; running: true; repeat: true; onTriggered: bar.now = new Date() }
    function poll() {
        Api.get("/system/status", function(ok, d) { if (ok) bar.online = d.network.available ? d.network.value.online : true })
        Api.get("/notifications", function(ok, d) { if (ok) bar.unread = d.length })
    }
    Timer { interval: 30000; running: true; repeat: true; triggeredOnStart: true; onTriggered: bar.poll() }
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("notify.") === 0) bar.poll() } }

    Row {
        anchors.left: parent.left; anchors.leftMargin: Theme.s5
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.s3
        Rectangle { visible: Theme.sideBar; width: 52; height: 52; radius: Theme.radiusControl; color: appsArea.pressed ? Qt.darker(Theme.accent, 1.15) : Theme.accent; anchors.verticalCenter: parent.verticalCenter
            Icon { anchors.centerIn: parent; name: "apps"; onAccent: true }
            MouseArea { id: appsArea; anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: bar.appsClicked() } }
        Icon { visible: !Theme.sideBar; name: "logo"; size: 26; anchors.verticalCenter: parent.verticalCenter }
        CText { text: "CLOAK"; font.letterSpacing: 5; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
    }
    Row {
        anchors.right: parent.right; anchors.rightMargin: Theme.s5
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.s3
        CText { visible: !Api.reachable; text: "Services starting…"; role: "small"; color: Theme.warning; anchors.verticalCenter: parent.verticalCenter }
        Rectangle {   // mini player
            visible: Media.current !== null
            anchors.verticalCenter: parent.verticalCenter
            height: 44; radius: Theme.buttonShape === "square" ? Theme.radiusControl : 22; color: Theme.walled ? Theme.cardColor : Theme.raised
            width: Math.min(360, mini.implicitWidth + 22)
            MouseArea { anchors.fill: parent; onClicked: bar.mediaClicked() }
            Row { id: mini; anchors.verticalCenter: parent.verticalCenter; x: 14; spacing: Theme.s2
                Icon { name: "music"; size: 18; anchors.verticalCenter: parent.verticalCenter }
                CText { text: Media.current ? Media.current.title : ""; width: Math.min(implicitWidth, 220); anchors.verticalCenter: parent.verticalCenter }
                IconButton { width: 36; height: 36; icon: Media.playing ? "pause" : "play"; onClicked: Media.control("toggle") } }
        }
        Icon { visible: !bar.online; name: "wifi-off"; size: 22; anchors.verticalCenter: parent.verticalCenter }
        IconButton { icon: bar.editing ? "check" : "edit"; filled: bar.editing; width: 44; height: 44; anchors.verticalCenter: parent.verticalCenter; onClicked: bar.editClicked() }
        Item {
            width: 44; height: 44; anchors.verticalCenter: parent.verticalCenter; objectName: "bell"
            Icon { name: "bell"; size: 24; anchors.centerIn: parent }
            Rectangle { visible: bar.unread > 0; width: Math.max(18, num.implicitWidth + 8); height: 18; radius: 9; color: Theme.restrained ? Theme.accent : "#FF5A4F"
                        anchors.right: parent.right; anchors.top: parent.top; anchors.topMargin: 2
                        CText { id: num; anchors.centerIn: parent; text: bar.unread > 99 ? "99+" : bar.unread; color: Theme.restrained ? Theme.textOnAccent : "#FFFFFF"; font.pixelSize: 11; font.weight: Font.DemiBold } }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: bar.bellClicked() }
        }
        Item { visible: !!Sky.now; width: wr.width; height: 44; anchors.verticalCenter: parent.verticalCenter
            Row { id: wr; anchors.verticalCenter: parent.verticalCenter; spacing: 6
                Icon { name: Sky.now ? "w-" + Sky.now.current.icon : ""; size: 26; anchors.verticalCenter: parent.verticalCenter }
                CText { text: Sky.now ? Math.round(Sky.now.current.temperature) + "°" : ""; role: "title"; font.weight: Font.Normal; anchors.verticalCenter: parent.verticalCenter } }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: bar.weatherClicked() } }
        CText { text: Api.clock24() ? Qt.formatTime(bar.now, "HH:mm") : Qt.formatTime(bar.now, "h:mm AP").split(" ")[0]; role: "title"; font.weight: Font.Medium; anchors.verticalCenter: parent.verticalCenter }
        Rectangle { visible: !!Api.me; width: 40; height: 40; radius: Theme.buttonShape === "square" ? 4 : 20; anchors.verticalCenter: parent.verticalCenter; color: Api.me ? Theme.hueFor(Api.me.name) : Theme.raised
            CText { anchors.centerIn: parent; text: Api.me ? Api.me.name.charAt(0).toUpperCase() : ""; font.weight: Font.Bold; color: Theme.inkOn(parent.color) }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: bar.settingsClicked() } }
    }
}
