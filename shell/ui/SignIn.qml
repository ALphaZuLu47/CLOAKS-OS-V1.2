import QtQuick
import "../design"
import "../client"

Item {
    id: si
    signal signedIn()
    property var users: []
    property int selected: users.length ? users[0].id : -1
    Component.onCompleted: Api.get("/auth/status", function(ok, d) { if (ok) si.users = d.users })
    Rectangle { anchors.fill: parent; color: Theme.background }
    Column {
        anchors.centerIn: parent
        spacing: Theme.s5
        CText { text: "Who's using CLOAK?"; role: "title"; anchors.horizontalCenter: parent.horizontalCenter }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: Theme.s3
            Repeater {
                model: si.users
                Rectangle {
                    width: 120; height: 120; radius: Theme.radiusCard
                    color: si.selected === modelData.id ? Theme.raised : Theme.card
                    border.color: si.selected === modelData.id ? Theme.accent : "transparent"
                    Column { anchors.centerIn: parent; spacing: Theme.s2
                        Rectangle { width: 48; height: 48; radius: 24; color: Theme.divider
                            anchors.horizontalCenter: parent.horizontalCenter
                            CText { anchors.centerIn: parent; text: modelData.name.charAt(0).toUpperCase(); role: "heading" } }
                        CText { text: modelData.name; anchors.horizontalCenter: parent.horizontalCenter; width: 104
                                horizontalAlignment: Text.AlignHCenter } }
                    MouseArea { anchors.fill: parent; onClicked: { si.selected = modelData.id; pad.reset() } }
                }
            }
        }
        PinPad {
            id: pad
            anchors.horizontalCenter: parent.horizontalCenter
            onSubmitted: (pin) => Api.post("/auth/login", { user_id: si.selected, pin: pin }, function(ok, d) {
                if (!ok) { pad.error = d.detail; pad.reset(); return }
                Api.setToken(d.token)
                Api.loadMe(function() { si.signedIn() })
            })
        }
    }
}
