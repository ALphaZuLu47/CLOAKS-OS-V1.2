import QtQuick
import "../design"
import "../client"

Item {
    id: l
    signal back()
    signal openApp(string id)
    signal openDesktopApp(string id, string name)
    property var cloakApps: []
    property var desktopApps: []
    Component.onCompleted: Api.get("/apps", function(ok, d) { if (ok) { l.cloakApps = d.cloak; l.desktopApps = d.desktop } })
    Rectangle { anchors.fill: parent; color: Theme.background }
    PageHeader { id: hdr; title: "Apps"; onBack: l.back(); x: Theme.s5 }
    Flickable {
        anchors.top: hdr.bottom; anchors.bottom: parent.bottom
        anchors.left: parent.left; anchors.right: parent.right
        anchors.margins: Theme.s6; anchors.topMargin: Theme.s3
        contentHeight: col.height; clip: true
        Column {
            id: col; width: parent.width; spacing: Theme.s5
            Grid {
                columns: 6; spacing: Theme.s5
                Repeater {
                    model: l.cloakApps
                    AppTile { name: modelData.name; appId: modelData.id; official: modelData.official_icon === true; onClicked: l.openApp(modelData.id) }
                }
            }
            CText { visible: l.desktopApps.length > 0; text: "DESKTOP APPS · OPEN IN DESKTOP MODE"; role: "small"
                    secondary: true; font.letterSpacing: 1.2 }
            Grid {
                columns: 6; spacing: Theme.s5
                Repeater {
                    model: l.desktopApps
                    AppTile { name: modelData.name; appId: modelData.id; official: true; onClicked: l.openDesktopApp(modelData.id, modelData.name) }
                }
            }
        }
    }
}
