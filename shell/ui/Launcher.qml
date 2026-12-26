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
    property var store: []
    property string problem: ""
    readonly property bool working: store.some(function(a) { return ["waiting", "installing", "removing"].indexOf(a.state) >= 0 })
    readonly property int cols: Math.max(3, Math.floor((col.width + Theme.s5) / (160 + Theme.s5)))
    function load() {
        Api.get("/apps", function(ok, d) { if (ok) { l.cloakApps = d.cloak; l.desktopApps = d.desktop } })
        Api.get("/apps/store", function(ok, d) { if (ok) l.store = d })
    }
    function act(app, what) { Api.post("/apps/store/" + app + "/" + what, {}, function(ok, d) { l.problem = ok ? "" : d.detail; l.load() }) }
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic === "apps.changed") l.load() } }
    Timer { interval: 3000; running: l.working; repeat: true; onTriggered: l.load() }

    Rectangle { anchors.fill: parent; color: Theme.background }
    PageHeader { id: hdr; title: "Apps"; onBack: l.back(); x: Theme.s5 }
    Flickable {
        objectName: "launcherScroll"
        anchors.top: hdr.bottom; anchors.bottom: parent.bottom
        anchors.left: parent.left; anchors.right: parent.right
        anchors.margins: Theme.s6; anchors.topMargin: Theme.s3
        contentHeight: col.height; clip: true; boundsBehavior: Flickable.StopAtBounds
        Column {
            id: col; width: parent.width; spacing: Theme.s5
            Grid {
                columns: l.cols; spacing: Theme.s5
                Repeater {
                    model: l.cloakApps
                    AppTile { name: modelData.name; appId: modelData.id; official: modelData.official_icon === true; onClicked: l.openApp(modelData.id) }
                }
            }
            CText { visible: l.desktopApps.length > 0; text: "DESKTOP APPS · OPEN IN DESKTOP MODE"; role: "small"
                    secondary: true; font.letterSpacing: 1.2 }
            Grid {
                columns: l.cols; spacing: Theme.s5
                Repeater {
                    model: l.desktopApps
                    AppTile { name: modelData.name; appId: modelData.id; official: true; onClicked: l.openDesktopApp(modelData.id, modelData.name) }
                }
            }
            CText { text: "GET MORE APPS"; role: "small"; secondary: true; font.letterSpacing: 1.2 }
            CText { visible: l.problem !== ""; text: l.problem; role: "small"; color: Theme.warning }
            Column { width: parent.width; spacing: Theme.s2
                Repeater { model: l.store
                    Rectangle {
                        id: item
                        readonly property bool busy: ["waiting", "installing", "removing"].indexOf(modelData.state) >= 0
                        width: parent.width; height: Math.max(88, words.height + Theme.s4 * 2); radius: Theme.radiusCard; color: Theme.cardColor
                        Column { id: words; anchors.left: parent.left; anchors.leftMargin: Theme.s5; anchors.right: btns.left; anchors.rightMargin: Theme.s4
                            anchors.verticalCenter: parent.verticalCenter; spacing: 2
                            CText { text: modelData.name; width: parent.width }
                            CText { role: "small"; secondary: true; width: parent.width; wrapMode: Text.WordWrap; text: modelData.about + " " + modelData.size + "." }
                            CText { role: "small"; width: parent.width; wrapMode: Text.WordWrap; visible: text !== ""
                                    color: modelData.state === "failed" ? Theme.warning : Theme.textPrimary
                                    text: modelData.state === "failed" ? "That didn't work: " + modelData.message
                                          : modelData.state === "waiting" ? "Starting…" : modelData.state === "removing" ? "Removing…"
                                          : modelData.state === "installing" ? modelData.message || "Installing…" : "" } }
                        Row { id: btns; anchors.right: parent.right; anchors.rightMargin: Theme.s5; anchors.verticalCenter: parent.verticalCenter; spacing: Theme.s2
                            CButton { visible: modelData.state === "installed" && modelData.open !== ""; text: "Open"; kind: "primary"; onClicked: l.openApp(modelData.open) }
                            CText { visible: modelData.state === "installed" && modelData.open === ""; text: "Installed"; secondary: true; anchors.verticalCenter: parent.verticalCenter }
                            CButton { visible: modelData.state === "installed" && modelData.can_remove && Api.can("system:admin"); text: "Remove"; kind: "quiet"; onClicked: l.act(modelData.id, "remove") }
                            CButton { visible: ["available", "failed"].indexOf(modelData.state) >= 0; enabled: Api.can("system:admin")
                                      text: modelData.state === "failed" ? "Try again" : "Install"; kind: "primary"; onClicked: l.act(modelData.id, "install") }
                            CButton { visible: item.busy; busy: true } } } }
                CText { visible: !Api.can("system:admin"); role: "small"; secondary: true; text: "Only the owner can install apps." }
            }
            Item { width: 1; height: Theme.s4 }
        }
    }
}
