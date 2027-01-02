import QtQuick
import "../design"
import "../client"

// Settings › USB devices: everything plugged into this computer, and what CLOAK does with it.
Flickable {
    id: p
    signal go(string section)
    contentHeight: col.height + Theme.s6; clip: true; boundsBehavior: Flickable.StopAtBounds
    property var list: null
    readonly property var plugged: (list || []).filter(function(d) { return !d.builtin })
    readonly property var inside: (list || []).filter(function(d) { return d.builtin })
    function load() { Api.get("/system/usb", function(ok, r) { if (ok && JSON.stringify(r.devices) !== JSON.stringify(p.list)) p.list = r.devices }) }
    Component.onCompleted: load()
    Timer { interval: 2500; running: p.visible; repeat: true; onTriggered: p.load() }
    readonly property var icons: ({ microphone: "mic", sound: "sound", zigbee: "radio", zwave: "radio", serial: "radio", camera: "camera", storage: "disk", keyboard: "keyboard", mouse: "apps", touch: "display", wireless: "bluetooth", network: "wifi" })
    component Plugged: ListRow {
        width: col.width; clickable: false; icon: p.icons[modelData.kind] || "plug"; title: modelData.name
        readonly property var use: modelData.input || modelData.output || null
        detail: [modelData.what, modelData.maker && modelData.name.toLowerCase().indexOf(modelData.maker.toLowerCase()) < 0 ? modelData.maker : "", use ? (use.current ? "In use" : "Ready") : "", modelData.status].filter(function(x) { return x }).join("  ·  ")
        CButton { visible: !!use && !use.current && Api.can("system:basic"); text: modelData.input ? "Use this mic" : "Use this speaker"; kind: "primary"
                  onClicked: Api.put("/system/sound", { kind: modelData.input ? "input" : "output", node: use.node }, function() { p.load() }) }
        CButton { visible: !!use && use.current; text: "Test in Sound"; onClicked: p.go("sound") }
        CButton { visible: (modelData.kind === "zigbee" || modelData.kind === "zwave") && modelData.ok; text: "Add devices"; kind: "primary"; onClicked: p.go("home") }
    }
    Column {
        id: col
        width: parent.width; spacing: Theme.s3
        CText { text: "USB devices"; role: "title"; font.weight: Font.Medium }
        CText { width: parent.width; wrapMode: Text.WordWrap; secondary: true; text: "Everything plugged into this computer. Plug something in and it appears within a few seconds." }
        Repeater { model: p.plugged; Plugged {} }
        CText { visible: p.list !== null && p.plugged.length === 0; text: "Nothing is plugged in right now."; secondary: true }
        CText { visible: p.inside.length > 0; text: "Built in"; role: "heading" }
        Repeater { model: p.inside; Plugged {} }
    }
}
