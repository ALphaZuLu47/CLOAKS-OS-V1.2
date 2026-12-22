import QtQuick
import "../design"
import "../client"

// A simple "when … then …" builder. Anything more involved can be asked of the assistant.
Sheet {
    id: s
    signal saved()
    property string when: "device"          // device | time
    property string sensorId: ""
    property string rule: ""                // e.g. "motion|eq|true"
    property string thenKind: "scene"       // scene | on | off | notify
    property var target: null               // scene id or device id
    property string error: ""
    function show() { when = "device"; sensorId = ""; rule = ""; thenKind = "scene"; target = null; error = ""; open() }
    readonly property var sensor: HomeStore.find(sensorId)
    readonly property var rules: {
        if (!sensor) return []
        var c = sensor.caps, out = []
        if (c.motion) out.push(["motion|eq|true", "detects motion"])
        if (c.contact) out.push(["contact|eq|true", "opens"], ["contact|eq|false", "closes"])
        if (c.leak) out.push(["leak|eq|true", "gets wet"])
        if (c.smoke) out.push(["smoke|eq|true", "detects smoke"])
        if (c.button) out.push(["button|changes|", "is pressed"])
        if (c.temperature) out.push(["temperature|above|25", "is above 25°"], ["temperature|below|17", "is below 17°"])
        if (c.lock) out.push(["lock|eq|unlocked", "is unlocked"], ["lock|eq|locked", "is locked"])
        if (c.power) out.push(["power|eq|true", "turns on"], ["power|eq|false", "turns off"])
        return out
    }
    function save() {
        var trig
        if (when === "time") {
            if (!/^\d\d:\d\d$/.test(at.text)) { error = "Type a time like 22:30"; return }
            trig = { type: "time", at: at.text }
        } else {
            if (!sensor || !rule) { error = "Choose a device and what should happen to it"; return }
            var r = rule.split("|"), v = r[2] === "true" ? true : r[2] === "false" ? false : isNaN(Number(r[2])) || r[2] === "" ? r[2] : Number(r[2])
            trig = { type: "device", device: sensorId, cap: r[0], op: r[1], value: v }
        }
        var act
        if (thenKind === "scene") act = { type: "scene", scene: target }
        else if (thenKind === "notify") act = { type: "notify", title: name.text || "CLOAK HOME" }
        else act = { type: "set", device: target, changes: { power: thenKind === "on" } }
        Api.post("/home/automations", { name: name.text || "Automation", trigger: trig, actions: [act] }, function(ok, d) {
            if (ok) { s.saved(); s.close() } else s.error = d.detail })
    }
    sheetHeight: parent ? parent.height * 0.82 : 600

    Flickable { anchors.fill: parent; clip: true; contentHeight: col.height
        Column { id: col; width: parent.width; spacing: Theme.s4
            CText { text: "New automation"; role: "title" }
            Field { id: name; width: parent.width; placeholderText: "Name, e.g. Hall light on motion" }
            CText { text: "When"; role: "heading" }
            Row { spacing: Theme.s2
                CButton { text: "A device changes"; kind: s.when === "device" ? "primary" : "quiet"; onClicked: s.when = "device" }
                CButton { text: "At a time"; kind: s.when === "time" ? "primary" : "quiet"; onClicked: s.when = "time" } }
            Field { id: at; visible: s.when === "time"; width: 200; placeholderText: "22:30" }
            Flow { visible: s.when === "device"; width: parent.width; spacing: Theme.s2
                Repeater { model: HomeStore.devices.filter(function(d) { return d.caps.motion || d.caps.contact || d.caps.leak || d.caps.smoke || d.caps.button || d.caps.temperature || d.caps.lock || d.caps.power })
                    CButton { text: modelData.name; kind: s.sensorId === modelData.id ? "secondary" : "quiet"; onClicked: { s.sensorId = modelData.id; s.rule = "" } } } }
            Flow { visible: s.when === "device" && s.rules.length > 0; width: parent.width; spacing: Theme.s2
                Repeater { model: s.rules
                    CButton { text: modelData[1]; kind: s.rule === modelData[0] ? "primary" : "quiet"; onClicked: s.rule = modelData[0] } } }
            CText { text: "Then"; role: "heading" }
            Row { spacing: Theme.s2
                Repeater { model: [["scene", "Run a scene"], ["on", "Turn on"], ["off", "Turn off"], ["notify", "Notify me"]]
                    CButton { text: modelData[1]; kind: s.thenKind === modelData[0] ? "primary" : "quiet"; onClicked: { s.thenKind = modelData[0]; s.target = null } } } }
            Flow { visible: s.thenKind !== "notify"; width: parent.width; spacing: Theme.s2
                Repeater { model: s.thenKind === "scene" ? HomeStore.scenes : HomeStore.devices.filter(function(d) { return !!d.caps.power })
                    CButton { text: modelData.name; kind: s.target === modelData.id ? "secondary" : "quiet"; onClicked: s.target = modelData.id } } }
            CText { width: parent.width; wrapMode: Text.WordWrap; role: "small"; secondary: true
                    text: "For safety, automations can lock doors but never unlock them." }
            CText { visible: s.error !== ""; text: s.error; color: Theme.critical; width: parent.width; wrapMode: Text.WordWrap }
            CButton { text: "Save"; kind: "primary"; onClicked: s.save() }
            Item { width: 1; height: Theme.s6 } } }
}
