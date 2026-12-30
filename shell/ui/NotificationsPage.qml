import QtQuick
import "../design"
import "../client"

Item {
    id: p
    signal back()
    signal openApp(string id)
    property var items: []
    property var current: null        // the one being read
    function load() { Api.get("/notifications", function(ok, d) { if (ok) p.items = d }) }
    function when(n) { return n ? Qt.formatDateTime(new Date(n.created_at.replace(" ", "T")), "ddd, MMM d, ") + Api.fmtTime(n.created_at.replace(" ", "T")) : "" }
    // Where a notification leads: [button, screen]
    function target(n) {
        if (!n) return null
        if (n.source === "updates") return ["Open Updates", "cloak.settings/updates"]
        if (n.source === "assistant") return ["Assistant settings", "cloak.settings/assistant"]
        if (n.source === "apps") return ["Open Apps", "launcher"]
        if (n.source === "tasks") return ["Open Tasks", "cloak.tasks"]
        if (n.source === "pim") return ["Open Timers", "cloak.timers"]
        if (n.source === "home") return ["Open Home", "cloak.home"]
        return null
    }
    function show(n) { current = n; sheet.open() }
    function dismiss(id) { Api.post("/notifications/" + id + "/dismiss", {}, function() { p.load() }) }
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("notify.") === 0) p.load() } }
    Rectangle { anchors.fill: parent; color: Theme.background }
    PageHeader { id: hdr; app: "cloak.notifications"; title: "Notifications"; onBack: p.back(); x: Theme.s6; y: Theme.s3; width: parent.width - Theme.s6 * 2
        CButton { text: "Clear all"; visible: p.items.length > 0; onClicked: Api.post("/notifications/dismiss-all", {}, function() { p.load() }) } }
    ListView {
        id: list; objectName: "notificationList"
        anchors.top: hdr.bottom; anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right
        anchors.margins: Theme.s6; anchors.topMargin: Theme.s3
        clip: true; spacing: Theme.s3; model: p.items; boundsBehavior: Flickable.StopAtBounds
        delegate: Rectangle {
            id: nt
            readonly property color c: modelData.priority === "high" ? Theme.critical : Theme.hueFor(modelData.source || "cloak")
            width: list.width; height: 80; radius: Theme.radiusTile; color: Theme.mix(Theme.card, c, modelData.priority === "high" ? 0.22 : 0.07)
            Rectangle { x: Theme.s4; width: 48; height: 48; radius: Theme.buttonShape === "square" ? 4 : 24; anchors.verticalCenter: parent.verticalCenter; color: Theme.fade(nt.c, 0.25)
                Icon { anchors.centerIn: parent; name: modelData.priority === "high" ? "zap" : ({ home: "home", tasks: "tasks", pim: "timer", updates: "download", assistant: "assistant", live: "radar", apps: "apps" })[modelData.source] || "bell" } }
            ListRow { anchors.fill: parent; anchors.leftMargin: 64; radius: Theme.radiusTile
                title: modelData.title
                detail: (modelData.body ? modelData.body.split("\n")[0] + "  " : "") + p.when(modelData)
                onClicked: p.show(modelData)
                IconButton { icon: "close"; onClicked: p.dismiss(modelData.id) } } }
        CText { visible: p.items.length === 0; text: "You're all caught up"; secondary: true }
    }
    Sheet { id: sheet; objectName: "notificationSheet"
        sheetHeight: Math.min(p.height * 0.8, Math.max(300, txt.implicitHeight + 230))
        Column { anchors.fill: parent; spacing: Theme.s3
            CText { text: p.current ? p.current.title : ""; role: "title"; width: parent.width; wrapMode: Text.WordWrap }
            CText { text: p.when(p.current); role: "small"; secondary: true }
            Flickable { width: parent.width; height: parent.height - 140; contentHeight: txt.height; clip: true; boundsBehavior: Flickable.StopAtBounds
                CText { id: txt; text: p.current ? p.current.body : ""; width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone } }
            Row { spacing: Theme.s2
                CButton { readonly property var t: p.target(p.current); visible: !!t; text: t ? t[0] : ""; kind: "primary"
                          onClicked: { var to = t[1]; sheet.close(); p.openApp(to) } }
                CButton { text: "Clear"; onClicked: { p.dismiss(p.current.id); sheet.close() } }
                CButton { text: "Close"; kind: "quiet"; onClicked: sheet.close() } } }
    }
}
