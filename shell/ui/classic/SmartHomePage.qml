import QtQuick
import ".." as Up
import "../../design"
import "../../client"

// CLOAK HOME's smart-home app: rooms and devices, scenes, automations, radios.
Item {
    id: p
    signal back()
    property string tab: "rooms"
    property var room: "all"               // "all" | "fav" | "none" | room id
    property var automations: []
    function loadAutomations() { Api.get("/home/automations", function(ok, d) { if (ok) p.automations = d }) }
    Component.onCompleted: { HomeStore.reload(); loadAutomations() }
    readonly property var shown: HomeStore.devices.filter(function(d) {
        return p.room === "all" || (p.room === "fav" ? d.favorite : p.room === "none" ? !d.room_id : d.room_id === p.room) })
    readonly property int cols: width > 1500 ? 5 : width > 1100 ? 4 : 3

    Rectangle { anchors.fill: parent; color: Theme.background }
    Column {
        anchors.fill: parent; anchors.margins: Theme.s6; anchors.topMargin: Theme.s3
        spacing: Theme.s4
        Up.PageHeader {
            title: "Home"
            subtitle: { var n = HomeStore.devices.length, on = HomeStore.devices.filter(function(d) { return d.kind === "light" && d.state.power }).length
                        return n === 0 ? "No devices yet" : n + " device" + (n === 1 ? "" : "s") + (on ? " · " + on + " light" + (on === 1 ? "" : "s") + " on" : "") }
            onBack: p.back()
            CButton { visible: Api.can("home:admin"); text: "Add device" + (HomeStore.foundCount ? "  (" + HomeStore.foundCount + " found)" : "")
                      icon: "plus"; kind: "primary"; onClicked: addSheet.show() }
        }
        Row { spacing: Theme.s2
            Repeater { model: [["rooms", "Rooms"], ["scenes", "Scenes"], ["automations", "Automations"], ["radios", "Radios"]]
                CButton { text: modelData[1]; kind: p.tab === modelData[0] ? "primary" : "quiet"; onClicked: p.tab = modelData[0] } } }

        // ---------------- rooms ----------------
        Flow { visible: p.tab === "rooms"; width: parent.width; spacing: Theme.s2
            Repeater { model: [{ id: "all", name: "All" }, { id: "fav", name: "★ Favourites" }].concat(HomeStore.rooms)
                                .concat(HomeStore.devices.some(function(d) { return !d.room_id }) ? [{ id: "none", name: "No room" }] : [])
                CButton { text: modelData.name; kind: p.room === modelData.id ? "secondary" : "quiet"; onClicked: p.room = modelData.id } } }
        Flickable {
            visible: p.tab === "rooms"; width: parent.width; height: parent.height - 220; clip: true; contentHeight: grid.height + Theme.s6
            Grid { id: grid; width: parent.width; columns: p.cols; spacing: Theme.s4
                Repeater { model: p.shown
                    DeviceTile { width: (grid.width - Theme.s4 * (p.cols - 1)) / p.cols; device: modelData; onDetails: sheet.show(modelData.id) } } }
            Column { visible: p.shown.length === 0; width: parent.width; spacing: Theme.s3; topPadding: Theme.s6
                Icon { name: "home"; size: 48; anchors.horizontalCenter: parent.horizontalCenter; opacity: 0.6 }
                CText { anchors.horizontalCenter: parent.horizontalCenter; secondary: true
                        text: HomeStore.devices.length ? "Nothing in this room yet." : "Add your first light, plug, lock or sensor." } } }

        // ---------------- scenes ----------------
        Flickable {
            visible: p.tab === "scenes"; width: parent.width; height: parent.height - 160; clip: true; contentHeight: sc.height
            Column { id: sc; width: parent.width; spacing: Theme.s4
                Grid { id: sg; width: parent.width; columns: p.cols; spacing: Theme.s4
                    Repeater { model: HomeStore.scenes
                        Card { width: (sg.width - Theme.s4 * (p.cols - 1)) / p.cols; height: 112; clickable: true
                               onClicked: { HomeStore.activate(modelData); toast.show(modelData.name) }
                            Row { spacing: Theme.s3
                                Icon { name: "scene"; size: 28; anchors.verticalCenter: parent.verticalCenter }
                                Column { CText { text: modelData.name; role: "heading" }
                                         CText { text: modelData.actions.length + " device" + (modelData.actions.length === 1 ? "" : "s"); role: "small"; secondary: true } } } } } }
                Card { visible: Api.can("home:admin"); width: parent.width; height: 150
                    Column { width: parent.width; spacing: Theme.s3
                        CText { text: "Save a scene from how things are right now"; role: "heading" }
                        CText { text: "Set the lights how you like them, then save every light, plug and blind in a room as a scene."; secondary: true; width: parent.width; wrapMode: Text.WordWrap }
                        Row { spacing: Theme.s3
                            Field { id: sceneName; width: 300; placeholderText: "Scene name, e.g. Movie night" }
                            Repeater { model: HomeStore.rooms
                                CButton { text: modelData.name; kind: "quiet"
                                    onClicked: { var ids = HomeStore.devices.filter(function(d) { return d.room_id === modelData.id }).map(function(d) { return d.id })
                                        Api.post("/home/scenes", { name: sceneName.text || modelData.name, from_devices: ids }, function(ok, d) {
                                            toast.show(ok ? "Saved " + d.name : d.detail); if (ok) { sceneName.text = ""; HomeStore.reload() } }) } } } } } } } }

        // ---------------- automations ----------------
        Flickable {
            visible: p.tab === "automations"; width: parent.width; height: parent.height - 160; clip: true; contentHeight: au.height
            Column { id: au; width: parent.width; spacing: Theme.s3
                CButton { visible: Api.can("home:admin"); text: "New automation"; icon: "plus"; onClicked: autoSheet.show() }
                CText { visible: p.automations.length === 0; secondary: true; width: parent.width; wrapMode: Text.WordWrap
                        text: "Automations run on their own: turn the hall light on when there's motion, lock up at 10:30 pm, warn you if a leak sensor gets wet." }
                Repeater { model: p.automations
                    ListRow { width: au.width; icon: "automation"; title: modelData.name; clickable: false
                        detail: (modelData.trigger.type === "time" ? "At " + modelData.trigger.at
                                 : "When " + ((HomeStore.find(modelData.trigger.device) || {}).name || "a device") + " " + modelData.trigger.cap
                                   + ({ eq: " is ", above: " goes above ", below: " goes below ", changes: " changes" })[modelData.trigger.op]
                                   + (modelData.trigger.op === "changes" ? "" : String(modelData.trigger.value)))
                                + (modelData.last_run ? "  ·  last ran " + modelData.last_run : "")
                        Toggle { checked: modelData.enabled; enabled: Api.can("home:admin")
                                 onToggled: (v) => Api.patch("/home/automations/" + modelData.id, { enabled: v }, function() { p.loadAutomations() }) } } } } }

        // ---------------- radios ----------------
        Column { visible: p.tab === "radios"; width: parent.width; spacing: Theme.s2
            Repeater { model: HomeStore.protocols
                ListRow { width: parent.width; clickable: false
                    icon: ({ matter: "scene", zigbee: "radio", zwave: "radio", bluetooth: "bluetooth", wifi: "wifi" })[modelData.protocol] || "sensor"
                    title: modelData.label + "  ·  " + HomeStore.devices.filter(function(d) { return d.protocol === modelData.protocol }).length + " devices"
                    detail: modelData.state === "connected" ? "Working" + (modelData.detail ? " (" + modelData.detail + ")" : "") : (modelData.detail || "Starting…")
                    Rectangle { width: 12; height: 12; radius: 6; color: modelData.state === "connected" ? Theme.good : Theme.warning } } }
            CText { width: parent.width; wrapMode: Text.WordWrap; secondary: true; role: "small"
                    text: "Everything runs on this device: no cloud account, and devices keep working without internet." } }
    }

    DeviceSheet { id: sheet }
    Up.AddDeviceSheet { id: addSheet }
    Up.AutomationSheet { id: autoSheet; onSaved: p.loadAutomations() }
    Toast { id: toast }
    Connections { target: HomeStore; function onError(m) { toast.show(m) } }
}
