pragma Singleton
import QtQuick
import QtCore
import QtWebSockets

// Typed access to the CLOAK API (cloakd on localhost). Every screen goes through
// here; nothing in the shell touches files, devices or the network directly.
QtObject {
    id: api
    property string base: "http://127.0.0.1:8470/api/v1"
    property string token: store.token
    property var me: null                 // {id, name, role, scopes}
    property bool reachable: false
    property bool resting: false          // the resting screen is showing: nothing behind it needs to move
    property var settings: ({})
    property var extensions: []            // installed AI-built extensions (see Settings › Developer)
    property var looks: null               // themes, fonts, accents, wallpapers (services/cloak/data/themes.json)
    signal event(string topic, var data)  // live updates from the event socket
    signal unauthorized()

    property Settings store: Settings {
        // An explicit file, so the shell needs no organisation name from its launcher.
        location: StandardPaths.writableLocation(StandardPaths.AppConfigLocation) + "/cloak-shell.ini"
        category: "session"
        property string token: ""
    }

    function setToken(t) { store.token = t; token = t; connectEvents() }
    function signOut() {
        if (token) request("POST", "/auth/logout")
        store.token = ""; token = ""; me = null; socket.active = false
    }
    function can(scope) { return me && me.scopes.indexOf(scope) >= 0 }

    // cb(ok, data, status). Errors come back as {detail: "..."} with ok=false.
    function request(method, path, body, cb) {
        var xhr = new XMLHttpRequest()
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE) return
            var data = null
            try { data = xhr.responseText ? JSON.parse(xhr.responseText) : null } catch (e) { data = { detail: xhr.responseText } }
            if (xhr.status === 0) { reachable = false; data = { detail: "CLOAK services are starting…" } }
            else reachable = true
            if (xhr.status === 401 && token) unauthorized()
            var ok = xhr.status >= 200 && xhr.status < 300
            if (!ok && data && typeof data.detail !== "string") data = { detail: JSON.stringify(data.detail) }
            if (cb) cb(ok, data, xhr.status)
        }
        xhr.open(method, base + path)
        if (token) xhr.setRequestHeader("Authorization", "Bearer " + token)
        if (body !== undefined && body !== null) {
            xhr.setRequestHeader("Content-Type", "application/json")
            xhr.send(JSON.stringify(body))
        } else xhr.send()
    }
    function get(path, cb) { request("GET", path, null, cb) }
    function post(path, body, cb) { request("POST", path, body || {}, cb) }
    function patch(path, body, cb) { request("PATCH", path, body, cb) }
    function put(path, body, cb) { request("PUT", path, body, cb) }
    function del(path, cb) { request("DELETE", path, null, cb) }

    function loadMe(cb) {
        get("/auth/me", function(ok, d) { if (ok) { me = d; loadSettings() } if (cb) cb(ok) })
    }
    function loadSettings() {
        get("/system/settings", function(ok, d) { if (ok) settings = d })
        if (!looks) get("/system/looks", function(ok, d) { if (ok) looks = d })
        loadExtensions()
    }
    function loadExtensions() { get("/developer/extensions", function(ok, d) { if (ok) extensions = d }) }
    function wallpaperUrl(id) {   // "photo:<hash>" -> URL the Image element can load
        return id && id.indexOf("photo:") === 0 ? base + "/system/wallpapers/" + id.slice(6) + ".jpg?token=" + encodeURIComponent(token) : ""
    }
    function extWidget(type) {   // "ext:<id>:<widget>" -> {title, qml_url, version} or null
        var parts = type.split(":")
        for (var i = 0; i < extensions.length; i++) {
            var e = extensions[i]
            if (e.id !== parts[1] || !e.enabled) continue
            for (var j = 0; j < e.widgets.length; j++)
                if (e.widgets[j].id === parts[2]) return { title: e.widgets[j].title, qml_url: e.widgets[j].qml_url, version: e.version }
        }
        return null
    }
    function setSetting(key, value, cb) {
        put("/system/settings/" + key, { value: value }, function(ok, d) {
            if (ok) { var s = settings; s[key] = d.value; settings = s; settingsChanged() }
            if (cb) cb(ok, d)
        })
    }

    property WebSocket socket: WebSocket {
        active: false
        onTextMessageReceived: (m) => {
            var ev = JSON.parse(m)
            if (ev.topic === "system.setting.changed") api.loadSettings()
            if (ev.topic === "extensions.changed") api.loadExtensions()
            api.event(ev.topic, ev.data)
        }
        onStatusChanged: (st) => { if (st === WebSocket.Error || st === WebSocket.Closed) retry.restart() }
    }
    property Timer retry: Timer { interval: 3000; onTriggered: api.connectEvents() }
    function connectEvents() {
        if (!token) return
        socket.active = false
        socket.url = base.replace("http", "ws") + "/events?token=" + encodeURIComponent(token)
        socket.active = true
    }

    // ---- formatting helpers shared by screens ------------------------------
    function clock24() { return settings["locale.clock_24h"] === true }
    function fmtTime(d) {
        if (typeof d === "string") d = new Date(d)
        return clock24() ? Qt.formatTime(d, "HH:mm") : Qt.formatTime(d, "h:mm AP")
    }
    function isoLocal(d) {   // Date -> "YYYY-MM-DDTHH:MM:SS" in local time
        function p(n) { return (n < 10 ? "0" : "") + n }
        return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) + "T" +
               p(d.getHours()) + ":" + p(d.getMinutes()) + ":" + p(d.getSeconds())
    }
    function dayStart(d) { return new Date(d.getFullYear(), d.getMonth(), d.getDate()) }
}
