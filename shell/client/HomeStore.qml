pragma Singleton
import QtQuick
import "../design"

// Smart-home state for every screen: devices, rooms, scenes, radios. Loaded once,
// then kept current from cloakd's live events (home.device.state etc.).
QtObject {
    id: h
    property var devices: []
    property var rooms: []
    property var scenes: []
    property var protocols: []
    property var discovered: []
    property var pairing: ({})          // protocol -> latest pairing message
    property int foundCount: 0
    property bool loaded: false
    signal error(string message)

    function reload() {
        Api.get("/home", function(ok, d) {
            if (!ok) return
            h.devices = d.devices; h.rooms = d.rooms; h.scenes = d.scenes; h.protocols = d.protocols
            h.foundCount = d.discovered; h.loaded = true
        })
    }
    function loadDiscovered() { Api.get("/home/discovered", function(ok, d) { if (ok) h.discovered = d }) }
    function find(id) { for (var i = 0; i < devices.length; i++) if (devices[i].id === id) return devices[i]; return null }
    function patchDevice(id, fn) {
        var list = devices.slice()
        for (var i = 0; i < list.length; i++) if (list[i].id === id) { list[i] = fn(JSON.parse(JSON.stringify(list[i]))); break }
        devices = list
    }

    // cb(ok, detail, status) - status 428 means "PIN needed"
    function set(id, changes, pin, cb) {
        var body = { changes: changes }
        if (pin) body.pin = pin
        // Show the change straight away; the device's own report confirms or corrects it.
        var before = find(id)
        patchDevice(id, function(d) { for (var k in changes) if (k !== "cover") d.state[k] = changes[k]; return d })
        Api.post("/home/devices/" + encodeURIComponent(id) + "/set", body, function(ok, d, status) {
            if (!ok && before) { patchDevice(id, function() { return before }); if (status !== 428) h.error(d.detail) }
            if (cb) cb(ok, d ? d.detail : "", status)
        })
    }
    function toggle(d) {
        if (d.caps.power) set(d.id, { power: !d.state.power })
        else if (d.caps.connected) set(d.id, { connected: !d.state.connected })
        else if (d.caps.cover) set(d.id, { cover: (d.state.position || 0) > 50 ? "close" : "open" })
    }
    function edit(id, body, cb) {
        Api.patch("/home/devices/" + encodeURIComponent(id), body, function(ok, d) { if (ok) reload(); else h.error(d.detail); if (cb) cb(ok) })
    }
    function activate(scene) {
        Api.post("/home/scenes/" + scene.id + "/activate", {}, function(ok, d) {
            if (!ok) h.error(d.detail); else if (d.errors.length) h.error("Some devices didn't respond: " + d.errors[0])
        })
    }
    function pair(protocol, params, cb) {
        Api.post("/home/pair/" + protocol, params, function(ok, d) { if (!ok) h.error(d.detail); if (cb) cb(ok, d) })
    }
    function protocol(p) { for (var i = 0; i < protocols.length; i++) if (protocols[i].protocol === p) return protocols[i]; return null }

    // Devices report Celsius; people see their own unit
    readonly property bool imperial: Api.settings["locale.units"] === "imperial"
    function deg(c, plain) { return (imperial ? Math.round(c * 9 / 5 + 32) : Math.round(c * 2) / 2) + (plain ? "" : "°") }
    function toShown(c) { return imperial ? Math.round(c * 9 / 5 + 32) : Math.round(c * 2) / 2 }
    function fromShown(v) { return imperial ? Math.round((v - 32) * 5 / 9 * 2) / 2 : v }
    function kind(k, room) { return devices.filter(function(d) { return d.kind === k && (room === undefined || d.room === room) }) }
    function lit(room) { return kind("light", room).filter(function(d) { return d.available && d.state.power }) }
    function allLights(on, room) { kind("light", room).forEach(function(d) { if (d.available && !!d.state.power !== on) set(d.id, { power: on }) }) }
    // The colour a lamp is really giving
    function lampColor(d) {
        var s = d.state
        if (s.color && !/^#(fff|ffffff)$/i.test(s.color)) return s.color
        var k = s.color_temp || 2900
        return k < 3000 ? "#FFC774" : k < 4200 ? "#FFE0B0" : "#DDE9FF"
    }
    // A tile's colour while the device is on (null: off)
    function glow(d) {
        if (alarm(d)) return Theme.critical
        if (!d.available || !isOn(d)) return null
        if (Theme.restrained) return Theme.accent
        if (d.kind === "light") return lampColor(d)
        if (d.state.lock) return Theme.warning                    // unlocked
        if (d.kind === "cover" || d.caps.contact) return Theme.hue(5)
        if (d.caps.motion) return Theme.hue(0)
        return Theme.accent
    }
    function calm(d) { return d.available && d.state.lock === "locked" }
    function percent(d) { return d.state.brightness !== undefined ? d.state.brightness : d.state.position !== undefined ? d.state.position : d.state.fan_speed !== undefined ? d.state.fan_speed : (d.state.power ? 100 : 0) }

    // What a device is doing, in a few words, for tiles and lists.
    function summary(d) {
        var s = d.state
        if (!d.available) return "Offline"
        if (s.lock) return s.lock === "locked" ? "Locked" : "Unlocked"
        if (d.kind === "thermostat") return (s.temperature !== undefined ? deg(s.temperature) : "") + (s.target_temp !== undefined && s.mode !== "off" ? ", set to " + deg(s.target_temp) : "")
        if (s.position !== undefined) return s.position === 0 ? "Closed" : s.position === 100 ? "Open" : s.position + "% open"
        if (s.connected !== undefined) return s.connected ? "Connected" : "Not connected"
        if (s.power !== undefined) return s.power ? (s.brightness !== undefined ? s.brightness + "%" : "On") + (s.power_w !== undefined ? " · " + s.power_w + " W" : "") : "Off"
        var bits = []
        if (s.temperature !== undefined) bits.push(deg(s.temperature))
        if (s.humidity !== undefined) bits.push(s.humidity + "%")
        if (s.motion !== undefined) bits.push(s.motion ? "Motion" : "Clear")
        if (s.contact !== undefined) bits.push(s.contact ? "Open" : "Closed")
        if (s.leak !== undefined) bits.push(s.leak ? "Leak!" : "Dry")
        if (s.smoke !== undefined) bits.push(s.smoke ? "Smoke!" : "OK")
        if (s.co2 !== undefined) bits.push(s.co2 + " ppm")
        return bits.join(" · ") || "Waiting for a reading"
    }
    function isOn(d) {
        var s = d.state
        if (s.power !== undefined) return s.power
        if (s.connected !== undefined) return s.connected
        if (s.lock) return s.lock === "unlocked"
        if (s.position !== undefined) return s.position > 0
        return s.motion === true || s.contact === true || s.leak === true || s.smoke === true
    }
    function alarm(d) { return d.state.leak === true || d.state.smoke === true }
    function icon(d) {
        if (d.kind === "light") return "bulb"
        if (d.kind === "plug") return "plug"
        if (d.kind === "lock") return d.state.lock === "unlocked" ? "unlock" : "lock"
        if (d.kind === "thermostat") return "thermostat"
        if (d.kind === "cover") return "blinds"
        if (d.kind === "fan") return "fan"
        if (d.kind === "speaker") return "sound"
        if (d.caps.motion) return "motion"
        if (d.caps.contact) return "door"
        if (d.caps.leak) return "drop"
        if (d.caps.temperature) return "thermostat"
        if (d.caps.button) return "power"
        return "sensor"
    }

    property Connections ev: Connections {
        target: Api
        function onEvent(topic, data) {
            if (topic.indexOf("home.") !== 0) return
            if (topic === "home.device.state") h.patchDevice(data.id, function(d) { d.state = data.state; d.available = true; return d })
            else if (topic === "home.device.available") h.patchDevice(data.id, function(d) { d.available = data.available; return d })
            else if (topic === "home.pairing") { var p = Object.assign({}, h.pairing); p[data.protocol] = data; h.pairing = p
                                                 if (data.done) h.reload() }
            else if (topic === "home.discovered") { h.foundCount += 1; h.loadDiscovered() }
            else if (topic === "home.device.updated" || topic === "home.device.removed") h.reload()
        }
        function onTokenChanged() { if (Api.token) h.reload() }
    }
    Component.onCompleted: if (Api.token) reload()
}
