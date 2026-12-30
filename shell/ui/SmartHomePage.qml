import QtQuick
import "../design"
import "../client"

// The home app: a side bar of what to look at, and cards for every room that scroll sideways.
Item {
    id: p
    signal back()
    signal openApp(string id)
    property string tab: "rooms"            // rooms | lights | climate | security | cameras | scenes | automations | radios
    property var automations: []
    function loadAutomations() { Api.get("/home/automations", function(ok, d) { if (ok) p.automations = d }) }
    Component.onCompleted: { HomeStore.reload(); loadAutomations(); House.watchers += 1 }
    Component.onDestruction: House.watchers -= 1
    readonly property var cams: House.now ? House.now.cameras : []
    readonly property var favs: HomeStore.devices.filter(function(d) { return d.favorite })
    readonly property var secure: HomeStore.devices.filter(function(d) { return d.caps.lock || d.caps.contact || d.caps.motion || d.caps.leak || d.caps.smoke || (d.kind === "cover" && /garage|gate|door/i.test(d.name)) })
    readonly property var climate: HomeStore.devices.filter(function(d) { return d.kind !== "thermostat" && (d.caps.temperature || d.kind === "fan" || d.caps.humidity || d.caps.co2) })
    readonly property int unlocked: secure.filter(function(d) { return d.state.lock === "unlocked" || d.state.contact === true }).length
    // [name, devices] for the room cards
    readonly property var panels: {
        var o = []
        if (favs.length) o.push({ name: "Favorites", list: favs, fav: true })
        HomeStore.rooms.forEach(function(r) { var l = HomeStore.devices.filter(function(d) { return d.room_id === r.id }); if (l.length) o.push({ name: r.name, list: l }) })
        var none = HomeStore.devices.filter(function(d) { return !d.room_id }); if (none.length) o.push({ name: "No room yet", list: none })
        return o
    }
    readonly property var tabs: [["rooms", "Rooms", "home"], ["lights", "Lights", "bulb"], ["climate", "Climate", "thermostat"], ["security", "Security", "lock"], ["cameras", "Cameras", "camera"],
                                 ["scenes", "Scenes", "scene"], ["automations", "Automations", "automation"], ["radios", "Connections", "radio"]]

    Rectangle { anchors.fill: parent; color: Theme.background }
    PageHeader {
        id: header; app: "cloak.home"
        x: Theme.s5; width: parent.width - Theme.s5 * 2
        title: p.tabs.filter(function(t) { return t[0] === p.tab })[0][1]
        subtitle: { var n = HomeStore.devices.length, on = HomeStore.lit().length
                    return n === 0 ? "No devices yet" : n + (n === 1 ? " device, " : " devices, ") + (on ? on + (on === 1 ? " light on" : " lights on") : "all lights off") + (p.unlocked ? ", " + p.unlocked + " unlocked or open" : "") }
        onBack: p.back()
        CButton { visible: HomeStore.lit().length > 0; text: "All lights off"; icon: "bulb"; onClicked: HomeStore.allLights(false) }
        CButton { text: "Live Home"; icon: "radar"; onClicked: p.openApp("cloak.live") }
        CButton { visible: Api.can("home:admin"); text: "Add" + (HomeStore.foundCount ? "  (" + HomeStore.foundCount + " found)" : ""); icon: "plus"; kind: "primary"; onClicked: addSheet.show() }
    }

    // ---- side bar ----
    Rectangle {
        id: side
        x: Theme.s5; anchors.top: header.bottom; anchors.topMargin: Theme.s2; anchors.bottom: parent.bottom; anchors.bottomMargin: Theme.s4
        width: 72; radius: Theme.buttonShape === "square" ? Theme.radiusControl : Math.max(Theme.radiusCard, 24); color: Theme.card
        border.width: Theme.borderWidth; border.color: Theme.borderColor
        Column { anchors.horizontalCenter: parent.horizontalCenter; y: Theme.s3; spacing: Math.min(Theme.s3, (side.height - 24 - 8 * 52) / 8)
            Repeater { model: p.tabs
                Rectangle {
                    readonly property bool on: p.tab === modelData[0]
                    // Each says how things are: lamps lit, warm rooms, a door left open
                    readonly property color hint: Theme.restrained ? "transparent" : modelData[0] === "lights" && HomeStore.lit().length ? Theme.lamp : modelData[0] === "security" ? (p.unlocked ? Theme.warning : Theme.good) : "transparent"
                    width: 52; height: 52; radius: Theme.buttonShape === "square" ? 4 : 16
                    color: on ? Theme.accent : sa.pressed ? Theme.pressed : hint.a > 0 ? Theme.fade(hint, 0.2) : "transparent"
                    Icon { anchors.centerIn: parent; name: modelData[2]; onAccent: parent.on }
                    Accessible.name: modelData[1]
                    MouseArea { id: sa; anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: p.tab = modelData[0] } } } }
    }
    Item {
        id: stage
        anchors.left: side.right; anchors.leftMargin: Theme.s4; anchors.right: parent.right; anchors.top: side.top; anchors.bottom: side.bottom
        // ---------------- rooms: one card each, side by side ----------------
        ListView {
            visible: p.tab === "rooms"; anchors.fill: parent; orientation: ListView.Horizontal; spacing: Theme.s4; model: p.panels; clip: true; rightMargin: Theme.s5; boundsBehavior: Flickable.StopAtBounds
            delegate: Card {
                id: room
                readonly property var lamps: modelData.list.filter(function(d) { return d.kind === "light" })
                readonly property var heat: modelData.list.filter(function(d) { return d.kind === "thermostat" })[0] || null
                readonly property var rest: modelData.list.filter(function(d) { return !room.heat || d.id !== room.heat.id })
                readonly property bool slider: !modelData.fav && lamps.length > 1
                width: Math.min(384, stage.width - 24); height: ListView.view.height; padding: Theme.s4
                Item { id: rh; width: parent.width; height: 40
                    CText { text: modelData.name; role: "heading"; anchors.verticalCenter: parent.verticalCenter }
                    CButton { visible: room.lamps.length > 0; anchors.right: parent.right; height: 38; anchors.verticalCenter: parent.verticalCenter
                              readonly property bool any: room.lamps.some(function(d) { return d.state.power })
                              text: any ? "All off" : "All on"; onClicked: { var v = !any; room.lamps.forEach(function(d) { if (d.available) HomeStore.set(d.id, { power: v }) }) } } }
                Flickable { anchors.top: rh.bottom; anchors.topMargin: Theme.s3; anchors.bottom: parent.bottom; width: parent.width; contentHeight: rc.height; clip: true; boundsBehavior: Flickable.StopAtBounds
                    Column { id: rc; width: parent.width; spacing: Theme.s2
                        RoomLights { visible: room.slider; width: parent.width; height: 230; lights: room.lamps; label: "Lights" }
                        Loader { active: !!room.heat; visible: active; width: parent.width; height: active ? 250 : 0; sourceComponent: Thermostat { device: room.heat; onDetails: sheet.show(room.heat.id) } }
                        Grid { columns: 2; spacing: Theme.s2; width: parent.width
                            Repeater { model: room.rest; DeviceTile { width: (rc.width - Theme.s2) / 2; height: 104; device: modelData; onDetails: sheet.show(modelData.id) } } } } }
            }
            CText { visible: HomeStore.loaded && p.panels.length === 0; anchors.centerIn: parent; secondary: true; text: "Add your first light, plug, lock or sensor." }
        }
        // ---------------- one kind at a time ----------------
        Flickable {
            visible: ["lights", "climate", "security", "cameras"].indexOf(p.tab) >= 0; anchors.fill: parent; anchors.rightMargin: Theme.s5; clip: true; contentHeight: kc.height + Theme.s4; boundsBehavior: Flickable.StopAtBounds
            Column { id: kc; width: parent.width; spacing: Theme.s4
                readonly property int cols: width > 1300 ? 5 : width > 900 ? 4 : 3
                readonly property real cw: (width - Theme.s3 * (cols - 1)) / cols
                Flow { visible: p.tab === "lights"; width: parent.width; spacing: Theme.s3
                    Repeater { model: p.tab === "lights" ? HomeStore.rooms.map(function(r) { return r.name }).filter(function(n) { return HomeStore.kind("light", n).length }) : []
                        RoomLights { width: kc.width > 900 ? (kc.width - Theme.s3 * 2) / 3 : (kc.width - Theme.s3) / 2; height: 250; label: modelData; lights: HomeStore.kind("light", modelData) } } }
                Flow { visible: p.tab === "climate"; width: parent.width; spacing: Theme.s3
                    Repeater { model: p.tab === "climate" ? HomeStore.kind("thermostat") : []
                        Thermostat { width: 320; height: 320; device: modelData; onDetails: sheet.show(modelData.id) } } }
                Flow { visible: p.tab === "security"; width: parent.width; spacing: Theme.s2
                    SegBar { visible: Api.can("home:locks") && !!House.now; value: House.now ? House.now.mode : ""; model: [["home", "Home", "home"], ["night", "Night", "moon"], ["away", "Away", "lock"]]; onChosen: (v) => House.setMode(v) }
                    CButton { height: 52; visible: HomeStore.devices.some(function(d) { return d.state.lock === "unlocked" }); text: "Lock every door"; icon: "lock"
                              onClicked: HomeStore.devices.forEach(function(d) { if (d.state.lock === "unlocked") HomeStore.set(d.id, { lock: "locked" }) }) } }
                Grid { visible: p.tab !== "cameras"; columns: kc.cols; spacing: Theme.s3
                    Repeater { model: p.tab === "lights" ? HomeStore.kind("light") : p.tab === "climate" ? p.climate : p.tab === "security" ? p.secure : []
                        DeviceTile { width: kc.cw; device: modelData; onDetails: sheet.show(modelData.id) } } }
                Grid { visible: p.tab === "cameras"; columns: p.cams.length > 1 ? 2 : 1; spacing: Theme.s3
                    Repeater { model: p.tab === "cameras" ? p.cams : []
                        CameraTile { camera: modelData; every: 1000; behind: Theme.background; width: p.cams.length > 1 ? (kc.width - Theme.s3) / 2 : Math.min(kc.width, 900); height: width * 9 / 16; onClicked: p.openApp("cloak.live") } } }
                CText { visible: p.tab === "cameras" && p.cams.length === 0; width: parent.width; wrapMode: Text.WordWrap; secondary: true
                        text: "No cameras yet. Open Live Home, choose Cameras, and add one by its web address. Any camera on your home network that gives a picture at an address works." } } }
        // ---------------- scenes ----------------
        Flickable {
            visible: p.tab === "scenes"; anchors.fill: parent; anchors.rightMargin: Theme.s5; clip: true; contentHeight: sc.height; boundsBehavior: Flickable.StopAtBounds
            Column { id: sc; width: parent.width; spacing: Theme.s4
                Grid { id: sg; width: parent.width; columns: 3; spacing: Theme.s3
                    Repeater { model: HomeStore.scenes
                        Card { id: sq; readonly property color c: Theme.hueFor(modelData.name); width: (sg.width - Theme.s3 * 2) / 3; height: 130; clickable: true; padding: Theme.s4
                               wash: Theme.restrained || Theme.hardShadow ? null : [Theme.mix(Theme.card, c, 0.42), Theme.mix(Theme.card, c, 0.18)]
                               onClicked: { HomeStore.activate(modelData); toast.show(modelData.name + " is on") }
                            Icon { name: "scene"; size: 30 }
                            Column { anchors.bottom: parent.bottom; CText { text: modelData.name; role: "heading" } CText { text: modelData.actions.length + (modelData.actions.length === 1 ? " device" : " devices"); secondary: true; font.pixelSize: Theme.sizeSmall + 1 } } } } }
                Card { visible: Api.can("home:admin"); width: parent.width; height: 164
                    Column { width: parent.width; spacing: Theme.s3
                        CText { text: "Save how things are right now as a scene"; role: "heading" }
                        CText { text: "Set the lights how you like them, name it, then pick the room."; secondary: true }
                        Row { spacing: Theme.s2
                            Field { id: sceneName; width: 280; placeholderText: "Scene name, e.g. Movie night" }
                            Repeater { model: HomeStore.rooms.filter(function(r) { return HomeStore.devices.some(function(d) { return d.room_id === r.id }) }).slice(0, 5)
                                CButton { text: modelData.name
                                    onClicked: { var ids = HomeStore.devices.filter(function(d) { return d.room_id === modelData.id }).map(function(d) { return d.id })
                                        Api.post("/home/scenes", { name: sceneName.text || modelData.name, from_devices: ids }, function(ok, d) {
                                            toast.show(ok ? "Saved " + d.name : d.detail); if (ok) { sceneName.text = ""; HomeStore.reload() } }) } } } } } } } }
        // ---------------- automations ----------------
        Flickable {
            visible: p.tab === "automations"; anchors.fill: parent; anchors.rightMargin: Theme.s5; clip: true; contentHeight: au.height; boundsBehavior: Flickable.StopAtBounds
            Column { id: au; width: parent.width; spacing: Theme.s2
                CButton { visible: Api.can("home:admin"); text: "New automation"; icon: "plus"; onClicked: autoSheet.show() }
                CText { visible: p.automations.length === 0; secondary: true; width: parent.width; wrapMode: Text.WordWrap; topPadding: Theme.s3
                        text: "Automations run on their own: turn the hall light on when there's motion, lock up at 10:30 pm, warn you if a leak sensor gets wet." }
                Repeater { model: p.automations
                    Rectangle { width: au.width; height: 76; radius: Theme.radiusTile; color: Theme.card
                    ListRow { width: parent.width; anchors.verticalCenter: parent.verticalCenter; icon: modelData.trigger.type === "time" ? "clock" : "automation"; title: modelData.name; clickable: false
                        detail: (modelData.trigger.type === "time" ? "At " + modelData.trigger.at
                                 : "When " + ((HomeStore.find(modelData.trigger.device) || {}).name || "a device") + " " + modelData.trigger.cap
                                   + ({ eq: " is ", above: " goes above ", below: " goes below ", changes: " changes" })[modelData.trigger.op]
                                   + (modelData.trigger.op === "changes" ? "" : String(modelData.trigger.value)))
                                + (modelData.last_run ? ", last ran " + modelData.last_run : "")
                        Toggle { checked: modelData.enabled; enabled: Api.can("home:admin")
                                 onToggled: (v) => Api.patch("/home/automations/" + modelData.id, { enabled: v }, function() { p.loadAutomations() }) } } } } } }
        // ---------------- radios ----------------
        Column { visible: p.tab === "radios"; width: parent.width - Theme.s5; spacing: Theme.s2
            Repeater { model: HomeStore.protocols
                Rectangle { width: parent.width; height: 72; radius: Theme.radiusTile; color: Theme.card
                ListRow { width: parent.width; anchors.verticalCenter: parent.verticalCenter; clickable: false
                    readonly property int n: HomeStore.devices.filter(function(d) { return d.protocol === modelData.protocol }).length
                    icon: ({ matter: "scene", zigbee: "radio", zwave: "radio", bluetooth: "bluetooth", wifi: "wifi" })[modelData.protocol] || "sensor"
                    title: modelData.label + (n ? ", " + n + (n === 1 ? " device" : " devices") : "")
                    detail: modelData.state === "connected" ? "Working" + (modelData.detail ? " (" + modelData.detail + ")" : "") : (modelData.detail || "Starting…")
                    Rectangle { width: 12; height: 12; radius: 6; color: modelData.state === "connected" ? Theme.good : Theme.warning } } } }
            CText { width: parent.width; wrapMode: Text.WordWrap; secondary: true; topPadding: Theme.s2
                    text: "Everything runs on this device: no cloud account, and devices keep working without internet." } }
    }

    DeviceSheet { id: sheet }
    AddDeviceSheet { id: addSheet }
    AutomationSheet { id: autoSheet; onSaved: p.loadAutomations() }
    Toast { id: toast }
    Connections { target: HomeStore; function onError(m) { toast.show(m) } }
}
