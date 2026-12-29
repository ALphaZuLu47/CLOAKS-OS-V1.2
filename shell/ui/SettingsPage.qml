import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import "../design"
import "../client"

Item {
    id: p
    signal back()
    signal sleepNow()
    signal switchToDesktop()
    property string section: "appearance"
    // Development: "--section=assistant" opens a section directly.
    Component.onCompleted: {
        var a = Qt.application.arguments.filter(function(x) { return x.indexOf("--section=") === 0 })
        if (a.length) section = a[0].slice(10)
        var r = Qt.application.arguments.filter(function(x) { return x.indexOf("--review=") === 0 })
        if (r.length) review.show(r[0].slice(9))
    }
    property string message: ""
    function save(key, value) {
        Api.setSetting(key, value, function(ok, d) {
            if (!ok) p.message = d.detail
            else if (d.hardware && !d.hardware.available) p.message = "Saved. " + d.hardware.reason + "."
            else p.message = ""
        })
    }
    readonly property var s: Api.settings
    // "Install on this PC" only appears while CLOAK runs from its USB stick
    property bool live: false
    Timer { running: true; interval: 10; onTriggered: Api.get("/system/install", function(ok, d) { if (ok) p.live = d.live }) }
    readonly property var sections: (p.live ? [{ id: "install", name: "Install on this PC", icon: "download" }] : []).concat([
        { id: "appearance", name: "Appearance", icon: "palette" }, { id: "display", name: "Display", icon: "display" }, { id: "input", name: "Keyboard, mouse, touch", icon: "keyboard" }, { id: "sound", name: "Sound", icon: "sound" },
        { id: "network", name: "Wi-Fi", icon: "wifi" }, { id: "time", name: "Date and time", icon: "clock" },
        { id: "weather", name: "Weather", icon: "location" }, { id: "assistant", name: "Assistant", icon: "assistant" },
        { id: "users", name: "Household", icon: "user" }, { id: "phones", name: "Phones", icon: "bell" }, { id: "updates", name: "Updates", icon: "download" }, { id: "developer", name: "Developer", icon: "apps" },
        { id: "power", name: "Power", icon: "power" }, { id: "about", name: "About CLOAK", icon: "info" } ])

    Rectangle { anchors.fill: parent; color: Theme.background }
    PageHeader { id: hdr; title: "Settings"; onBack: p.back(); x: Theme.s6; width: parent.width - Theme.s6 * 2
        CButton { text: "Desktop mode"; icon: "desktop"; onClicked: p.switchToDesktop() } }
    Flickable {
        id: navf
        anchors.top: hdr.bottom; anchors.left: parent.left; anchors.bottom: parent.bottom; anchors.margins: Theme.s6; anchors.topMargin: Theme.s3
        width: 300; contentHeight: nav.height; clip: true; boundsBehavior: Flickable.StopAtBounds
    Column {
        id: nav
        width: 300; spacing: Theme.s1
        Repeater { model: p.sections
            ListRow { width: nav.width; icon: modelData.icon; title: modelData.name; selected: p.section === modelData.id
                      onClicked: { p.section = modelData.id; p.message = "" } } }
    } }
    Card {
        anchors.top: navf.top; anchors.left: navf.right; anchors.leftMargin: Theme.s5
        anchors.right: parent.right; anchors.rightMargin: Theme.s6; anchors.bottom: parent.bottom; anchors.bottomMargin: Theme.s6
        Loader { id: body; anchors.fill: parent; anchors.bottomMargin: 32
                 sourceComponent: ({ appearance: appearance, display: display, sound: sound, network: network, time: time, weather: weather,
                                     assistant: assistant, users: users, phones: phones, updates: updates, install: install, input: inputPage, developer: developer, power: power, about: about })[p.section] }
        CText { anchors.bottom: parent.bottom; text: p.message; color: Theme.warning; role: "small"; width: parent.width; wrapMode: Text.WordWrap }
    }

    component Heading: CText { role: "heading"; bottomPadding: Theme.s2 }
    // A label with its choices on the line below, for rows with many options
    component ChoiceRow: Column {
        property string label: ""
        property string hint: ""
        default property alias choices: flow.data
        width: parent ? parent.width : 0; spacing: Theme.s2; topPadding: Theme.s2; bottomPadding: Theme.s3
        CText { text: label }
        CText { text: hint; role: "small"; secondary: true; visible: hint !== ""; width: parent.width; wrapMode: Text.WordWrap }
        Flow { id: flow; width: parent.width; spacing: Theme.s2 }
    }
    component SettingRow: Item {
        property string label: ""
        property string hint: ""
        default property alias control: holder.data
        width: parent ? parent.width : 0; height: 72
        Column { anchors.verticalCenter: parent.verticalCenter
            CText { text: label }
            CText { text: hint; role: "small"; secondary: true; visible: hint !== "" } }
        Item { id: holder; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
               width: childrenRect.width; height: childrenRect.height }
    }

    Component { id: appearance
        Flickable { id: af; contentHeight: ac2.height + Theme.s5; clip: true; boundsBehavior: Flickable.StopAtBounds
        Column { id: ac2; width: af.width; spacing: Theme.s3
            readonly property var lk: Api.looks
            readonly property var cur: lk ? (lk.themes.filter(function(t) { return t.id === p.s["appearance.theme"] })[0] || lk.themes[0]) : null
            function fam(id) { var f = lk.fonts.filter(function(x) { return x.id === id })[0]; return f ? f.family : "Inter" }
            Heading { text: "Appearance" }
            CText { text: "THEME · " + (ac2.lk ? ac2.lk.themes.length : 0) + " STYLES"; role: "small"; secondary: true; font.letterSpacing: 1.2 }
            CText { text: "Each theme brings its own font and widget shapes. Pick one, then make it yours with an accent colour."
                    secondary: true; width: parent.width; wrapMode: Text.WordWrap }
            Grid { columns: 5; spacing: Theme.s2; width: parent.width
                Repeater { model: ac2.lk ? ac2.lk.themes : []
                    Item {
                        id: tp
                        readonly property var st: ac2.lk.styles.filter(function(x) { return x.id === modelData.style })[0]
                        readonly property var fo: ac2.lk.fonts.filter(function(x) { return x.id === modelData.font })[0]
                        width: (ac2.width - Theme.s2 * 4) / 5; height: 142
                        Rectangle { id: sw; width: parent.width; height: 96; radius: 14; color: modelData.bg
                            border.width: p.s["appearance.theme"] === modelData.id ? 2 : 0; border.color: Theme.accent
                            Rectangle { visible: tp.st.shadow === "hard"; x: 16; y: 16; width: parent.width - 24; height: 56; color: modelData.ink
                                        radius: Math.min(14, modelData.radius) }
                            Rectangle { x: 12; y: 12; width: parent.width - 24; height: 56; radius: Math.min(14, modelData.radius); color: modelData.card
                                border.width: tp.st.border; border.color: tp.st.tone === "accent" ? modelData.accent : tp.st.tone === "ink" ? modelData.ink : modelData.divider
                                Text { x: 10; y: 6; text: tp.st.header === "caps" ? "WEATHER" : "Weather"; color: modelData.ink; opacity: 0.7
                                       font.family: Theme.loadedFonts[modelData.font] || (tp.fo ? tp.fo.family : "Inter"); font.pixelSize: 10
                                       font.letterSpacing: tp.st.header === "caps" ? 1.5 : 0 }
                                Text { x: 10; y: 20; text: "6:08"; color: modelData.ink
                                       font.family: Theme.loadedFonts[modelData.font] || (tp.fo ? tp.fo.family : "Inter"); font.pixelSize: 22 } }
                            Rectangle { anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 10; width: 34; height: 14
                                        radius: tp.st.button === "pill" ? 7 : tp.st.button === "square" ? 1 : 4; color: modelData.accent } }
                        CText { anchors.top: sw.bottom; anchors.topMargin: 4; text: modelData.name; role: "small"; font.weight: Font.Medium; width: parent.width }
                        CText { anchors.top: sw.bottom; anchors.topMargin: 22; text: tp.st.name + " · " + (tp.fo ? tp.fo.name : ""); role: "small"; muted: true; width: parent.width }
                        // A new theme starts with its own accent
                        MouseArea { anchors.fill: parent; onClicked: { p.save("appearance.theme", modelData.id); p.save("appearance.accent", null) } } } } }

            CText { text: "ACCENT COLOUR"; role: "small"; secondary: true; font.letterSpacing: 1.2; topPadding: Theme.s3 }
            Flow { width: parent.width; spacing: Theme.s2
                CButton { text: "Theme's own"; kind: p.s["appearance.accent"] ? "secondary" : "primary"; onClicked: p.save("appearance.accent", null) }
                Repeater { model: ac2.lk ? ac2.lk.accents : []
                    Rectangle { width: 44; height: 44; radius: 22; color: modelData
                        border.width: p.s["appearance.accent"] === modelData ? 3 : 1
                        border.color: p.s["appearance.accent"] === modelData ? Theme.textPrimary : Theme.divider
                        MouseArea { anchors.fill: parent; anchors.margins: -2; onClicked: p.save("appearance.accent", modelData) } } }
                Field { id: hex; width: 140; placeholderText: "#RRGGBB"; maximumLength: 7
                        onAccepted: p.save("appearance.accent", text.toUpperCase()) }
                CButton { text: "Use"; enabled: /^#[0-9A-Fa-f]{6}$/.test(hex.text); onClicked: p.save("appearance.accent", hex.text.toUpperCase()) } }

            CText { text: "WALLPAPER"; role: "small"; secondary: true; font.letterSpacing: 1.2; topPadding: Theme.s3 }
            Grid { columns: 6; spacing: Theme.s2; width: parent.width
                Repeater { model: ac2.lk ? ac2.lk.wallpapers : []
                    Rectangle { width: (ac2.width - Theme.s2 * 5) / 6; height: 72; radius: 12
                        color: modelData.stops ? modelData.stops[0] : Theme.background
                        gradient: modelData.stops ? grad.createObject(this, { stops: modelData.stops }) : null
                        border.width: p.s["appearance.wallpaper"] === modelData.id ? 2 : 1
                        border.color: p.s["appearance.wallpaper"] === modelData.id ? Theme.accent : Theme.divider
                        CText { anchors.left: parent.left; anchors.bottom: parent.bottom; anchors.margins: 8; text: modelData.name; role: "small"
                                color: modelData.stops && Theme.luminance(modelData.stops[1]) > 0.4 ? "#111111" : "#FFFFFF" }
                        MouseArea { anchors.fill: parent; onClicked: p.save("appearance.wallpaper", modelData.id) } } }
                Repeater { model: ac2.photos
                    Rectangle { width: (ac2.width - Theme.s2 * 5) / 6; height: 72; radius: 12; clip: true; color: Theme.raised
                        border.width: p.s["appearance.wallpaper"] === modelData ? 2 : 1
                        border.color: p.s["appearance.wallpaper"] === modelData ? Theme.accent : Theme.divider
                        Image { anchors.fill: parent; anchors.margins: 1; source: Api.wallpaperUrl(modelData); fillMode: Image.PreserveAspectCrop; asynchronous: true }
                        MouseArea { anchors.fill: parent; onClicked: p.save("appearance.wallpaper", modelData) } } }
            }
            property var photos: []
            Component.onCompleted: Api.get("/system/wallpapers", function(ok, d) { if (ok) ac2.photos = d })
            Row { spacing: Theme.s2
                CButton { text: "Photo from a USB drive"; icon: "image"; onClicked: picker.open() } }
            SettingRow { label: "Darken wallpaper"; hint: "Keeps text readable over busy photos"
                CSlider { width: 360; from: 0; to: 80; value: p.s["appearance.wallpaper_dim"] !== undefined ? p.s["appearance.wallpaper_dim"] : 25
                          onReleased: (v) => p.save("appearance.wallpaper_dim", v) } }
            SettingRow { label: "Dashboard columns"; hint: "Rearrange widgets with the pencil on the home screen"
                Row { spacing: Theme.s2
                    Repeater { model: [3, 4]
                        CButton { text: modelData; kind: (p.s["dashboard.columns"] || 3) === modelData ? "primary" : "secondary"
                                  onClicked: p.save("dashboard.columns", modelData) } } } }
            CButton { text: "Reset appearance"; kind: "quiet"
                onClicked: { p.save("appearance.accent", null); p.save("appearance.theme", "cloak"); p.save("appearance.wallpaper", "none"); p.save("dashboard.columns", 3) } }
        } } }

    // Gradient used by wallpaper previews.
    Component { id: grad
        Gradient { property var stops: []; orientation: Gradient.Vertical
            GradientStop { position: 0; color: stops[0] || "black" }
            GradientStop { position: 0.55; color: stops[1] || "black" }
            GradientStop { position: 1; color: stops[stops.length - 1] || "black" } } }

    // Pick a photo from a USB drive for the wallpaper.
    FileDialog {
        id: picker
        title: "Choose a photo"
        nameFilters: ["Photos (*.jpg *.jpeg *.png *.webp)"]
        currentFolder: "file:///media"
        onAccepted: Api.post("/system/wallpapers/import", { path: decodeURIComponent(selectedFile.toString().replace("file://", "")) }, function(ok, d) {
            if (ok) p.save("appearance.wallpaper", d.id); else p.message = d.detail })
    }

    Component { id: display
        Flickable { contentHeight: dc.height; clip: true
        Column { id: dc; width: parent.width; spacing: Theme.s2
            property var st: null
            function load() { Api.get("/system/display", function(ok, d) { if (ok) dc.st = d }) }
            // Resolution, size and rotation changes must be confirmed or they're undone after 15 s,
            // so a mode the screen can't show never leaves a black screen.
            function change(key, v) {
                Api.setSetting(key, v, function(ok, d) {
                    if (!ok) { p.message = d.detail; return }
                    if (d.confirm) { keep.token = d.confirm.token; keep.left = d.confirm.seconds; keep.open() }
                    later.restart()
                })
            }
            function pct(x) { return Math.round(x * 100) + "%" }
            Component.onCompleted: load()
            Timer { id: later; interval: 2500; onTriggered: { dc.load(); Api.loadSettings() } }
            Heading { text: "Display" }
            CText { visible: !!dc.st && !dc.st.detected; width: parent.width; wrapMode: Text.WordWrap; secondary: true; role: "small"
                    text: "CLOAK hasn't read this screen yet. Auto settings apply as soon as it does." }
            CText { visible: !!dc.st && !!dc.st.screen; secondary: true; role: "small"; width: parent.width; wrapMode: Text.WordWrap
                    text: dc.st && dc.st.screen ? (dc.st.screen.description || dc.st.screen.name) + (dc.st.screen.inches ? " · " + dc.st.screen.inches + "-inch" : "")
                          + (dc.st.effective ? " · showing " + dc.st.effective.width + "×" + dc.st.effective.height + " at " + dc.pct(dc.st.effective.scale) : "") : "" }
            ChoiceRow { label: "Resolution"; hint: dc.st && dc.st.auto ? "Auto uses the screen's native " + dc.st.auto.width + "×" + dc.st.auto.height : "Auto uses the screen's native resolution"
                    Repeater { model: dc.st ? ["auto"].concat(dc.st.resolutions.slice(0, 5)) : ["auto"]
                        CButton { text: modelData === "auto" ? "Auto" : modelData.replace("x", "×"); kind: (Api.settings["display.resolution"] || "auto") === modelData ? "primary" : "secondary"
                                  onClicked: dc.change("display.resolution", modelData) } } }
            ChoiceRow { label: "Size"; hint: dc.st && dc.st.auto ? "Makes everything bigger or smaller. Auto picks " + dc.pct(dc.st.auto.scale) + " for this screen" : "Makes everything bigger or smaller"
                    Repeater { model: ["auto", 1, 1.25, 1.5, 1.75, 2, 2.5, 3]
                        CButton { text: modelData === "auto" ? "Auto" : dc.pct(modelData); kind: (Api.settings["display.scale"] || "auto") === modelData ? "primary" : "secondary"
                                  onClicked: dc.change("display.scale", modelData) } } }
            ChoiceRow { label: "Rotation"; hint: "For a screen mounted on its side or upside down"
                    Repeater { model: [["landscape", "Landscape"], ["portrait", "Portrait"], ["landscape-flipped", "Landscape, flipped"], ["portrait-flipped", "Portrait, flipped"]]
                        CButton { text: modelData[1]; kind: (Api.settings["display.rotation"] || "landscape") === modelData[0] ? "primary" : "secondary"
                                  onClicked: dc.change("display.rotation", modelData[0]) } } }
            SettingRow { label: "Text size"; hint: "Text only, on top of Size"
                Row { spacing: Theme.s2
                    Repeater { model: [[0.85, "Small"], [1, "Default"], [1.15, "Large"], [1.3, "Larger"], [1.5, "Largest"]]
                        CButton { text: modelData[1]; kind: (Api.settings["display.text_size"] || 1) === modelData[0] ? "primary" : "secondary"
                                  onClicked: Api.setSetting("display.text_size", modelData[0]) } } } }
            SettingRow { label: "Brightness"
                CSlider { width: 360; from: 5; to: 100; value: p.s["display.brightness"] || 80; onReleased: (v) => p.save("display.brightness", v) } }
            SettingRow { label: "Sleep after"; hint: "Shows a dim clock. Tap, click or press a key to wake"
                Row { spacing: Theme.s2
                    Repeater { model: [0, 5, 10, 30]
                        CButton { text: modelData === 0 ? "Never" : modelData + " min"; kind: p.s["display.sleep_minutes"] === modelData ? "primary" : "secondary"
                                  onClicked: p.save("display.sleep_minutes", modelData) } } } }
            SettingRow { label: "Dim at night"
                Toggle { checked: !!p.s["display.night_dim"]; onToggled: (v) => p.save("display.night_dim", v) } }
            SettingRow { label: "Reduce motion"
                Toggle { checked: !!p.s["appearance.reduce_motion"]; onToggled: (v) => p.save("appearance.reduce_motion", v) } }

            Popup { id: keep; objectName: "keepDisplay"; parent: Overlay.overlay; anchors.centerIn: parent; modal: true; closePolicy: Popup.NoAutoClose
                width: 460; padding: Theme.s5
                property string token: ""
                property int left: 15
                background: Rectangle { color: Theme.raised; radius: Theme.radiusCard; border.width: 1; border.color: Theme.divider }
                Timer { running: keep.visible; interval: 1000; repeat: true
                        onTriggered: { keep.left--; if (keep.left <= 0) { keep.close(); p.message = "Display settings put back."; later.restart() } } }
                Column { width: parent.width; spacing: Theme.s4
                    CText { text: "Keep these display settings?"; role: "heading" }
                    CText { width: parent.width; wrapMode: Text.WordWrap; secondary: true
                            text: "Going back to the previous settings in " + keep.left + " s." }
                    Row { spacing: Theme.s2; anchors.right: parent.right
                        CButton { text: "Go back"; onClicked: Api.post("/system/display/revert", { token: keep.token }, function() { keep.close(); later.restart() }) }
                        CButton { text: "Keep"; kind: "primary"
                                  onClicked: Api.post("/system/display/confirm", { token: keep.token }, function(ok, d) { keep.close(); p.message = ok ? "" : d.detail; dc.load() }) } } } }
        } } }

    Component { id: sound
        Column { spacing: Theme.s2
            Heading { text: "Sound" }
            SettingRow { label: "Volume"
                CSlider { width: 360; value: p.s["audio.volume"] !== undefined ? p.s["audio.volume"] : 50; onReleased: (v) => p.save("audio.volume", v) } }
            CText { text: "Speakers, Bluetooth audio and multiroom arrive in the media milestone."; secondary: true; role: "small" }
        } }

    Component { id: network
        Column { id: netCol; spacing: Theme.s3
            property var nets: null
            property string reason: ""
            property string joining: ""
            function scan() { Api.get("/system/network/wifi", function(ok, d) {
                if (!ok) { reason = d.detail; return }
                if (!d.available) { reason = d.reason; nets = []; return }
                if (!d.ok) { reason = d.reason; nets = []; return }
                reason = ""; nets = d.value }) }
            Component.onCompleted: scan()
            Row { spacing: Theme.s3; Heading { text: "Wi-Fi" } CButton { text: "Scan"; onClicked: netCol.scan() } }
            CText { visible: netCol.reason !== ""; text: netCol.reason; secondary: true; wrapMode: Text.WordWrap; width: parent.width }
            Repeater { model: netCol.nets || []
                ListRow { width: netCol.width; icon: "wifi"; title: modelData.ssid
                          detail: modelData.connected ? "Connected" : modelData.signal + "%" + (modelData.secure ? " · Secured" : "")
                          onClicked: netCol.joining = modelData.ssid } }
            Row { visible: netCol.joining !== "" && Api.can("system:admin"); spacing: Theme.s3
                Field { id: pw; width: 320; placeholderText: "Password for " + netCol.joining; secret: true }
                CButton { text: "Join"; kind: "primary"
                    onClicked: Api.post("/system/network/wifi", { ssid: netCol.joining, password: pw.text || null }, function(ok, d) {
                        p.message = ok ? "" : d.detail; if (ok) { netCol.joining = ""; netCol.scan() } }) } }
        } }

    Component { id: time
        Column { spacing: Theme.s2
            Heading { text: "Date and time" }
            SettingRow { label: "24-hour clock"
                Toggle { checked: !!p.s["locale.clock_24h"]; onToggled: (v) => p.save("locale.clock_24h", v) } }
            SettingRow { label: "Time zone"; hint: Api.can("system:admin") ? "" : "Only the owner can change this"
                CText { text: p.s["locale.timezone"] || ""; secondary: true } }
            Row { visible: Api.can("system:admin"); spacing: Theme.s3
                Field { id: tzq; width: 320; placeholderText: "Search time zones, e.g. Los_Angeles" }
                CButton { text: "Find"; onClicked: Api.get("/system/timezones", function(ok, d) {
                    if (ok) tzList.model = d.filter(function(z) { return z.toLowerCase().indexOf(tzq.text.toLowerCase()) >= 0 }).slice(0, 6) }) } }
            Repeater { id: tzList; model: []
                ListRow { width: 480; title: modelData; onClicked: p.save("locale.timezone", modelData) } }
        } }

    Component { id: weather
        Column { id: wc; spacing: Theme.s3
            property var places: []
            Heading { text: "Weather" }
            SettingRow { label: "Location"; CText { text: p.s["weather.location"] ? p.s["weather.location"].name : "Not set"; secondary: true } }
            Row { spacing: Theme.s3
                Field { id: q; width: 320; placeholderText: "Town or city"; onAccepted: findBtn.clicked() }
                CButton { id: findBtn; text: "Search"; onClicked: Api.get("/weather/places?q=" + encodeURIComponent(q.text), function(ok, d) {
                    if (ok) wc.places = d; else p.message = d.detail }) } }
            Repeater { model: wc.places
                ListRow { width: 480; icon: "location"; title: modelData.name; detail: modelData.region
                    onClicked: { p.save("weather.location", { name: modelData.name, latitude: modelData.latitude, longitude: modelData.longitude }); wc.places = [] } } }
            SettingRow { label: "Units"
                Row { spacing: Theme.s2
                    CButton { text: "°C, km/h"; kind: p.s["locale.units"] === "metric" ? "primary" : "secondary"; onClicked: p.save("locale.units", "metric") }
                    CButton { text: "°F, mph"; kind: p.s["locale.units"] === "imperial" ? "primary" : "secondary"; onClicked: p.save("locale.units", "imperial") } } }
            CText { text: "Forecasts from Open-Meteo.com"; role: "small"; muted: true }
        } }

    Component { id: assistant
        Flickable { contentHeight: ac.height + Theme.s5; clip: true; boundsBehavior: Flickable.StopAtBounds
        Column { id: ac; width: parent.width; spacing: Theme.s3
            property var cfg: null
            property string fullKey: ""
            property bool needsWorkspace: false
            property string result: ""
            property bool resultGood: true
            function said(text, good) { result = text; resultGood = good }
            function answer(ok, d, works, before) {
                if (!ok) said(d.detail, false)
                else said(d.verified === true && !d.reason ? works : (before || "") + d.reason, d.verified === true && !d.reason)
            }
            property var local: null
            property var store: null
            function refresh() {
                Api.get("/assistant/config", function(ok, d) { if (ok) ac.cfg = d })
                Api.get("/assistant/local/status", function(ok, d) { if (ok) ac.local = d })
                Api.get("/apps/store", function(ok, d) { if (ok) ac.store = d.filter(function(a) { return a.id === "local-ai" })[0] || null })
            }
            function use(v) { p.save("assistant.provider", v); refresh() }
            Component.onCompleted: refresh()
            Timer { interval: 4000; repeat: true; onTriggered: ac.refresh()
                    running: !!ac.store && ["waiting", "installing"].indexOf(ac.store.state) >= 0 }
            readonly property string provider: p.s["assistant.provider"] || "none"
            readonly property bool owner: Api.can("assistant:configure")
            readonly property bool usesLocal: provider === "local" || provider === "both"
            readonly property bool usesClaude: provider === "anthropic" || provider === "both"
            Heading { text: "Assistant" }
            CText { width: parent.width; wrapMode: Text.WordWrap; secondary: true
                    text: "Tasks, notes, timers, alarms, your calendar and the weather always work on the device. " +
                          "Choose what answers everything else." }
            ChoiceRow { label: "Answer other questions with"
                hint: !ac.owner ? "Only the owner can change this"
                    : ({ none: "Nothing else is answered.", local: "Private: nothing you say leaves your home.",
                         anthropic: "Every other question goes to Claude.",
                         both: "This device answers what it can. Harder requests go to Claude by themselves." })[ac.provider]
                Repeater { model: [["none", "Off"], ["local", "On this device"], ["anthropic", "Claude"], ["both", "Both, automatically"]]
                    CButton { text: modelData[1]; enabled: ac.owner; kind: ac.provider === modelData[0] ? "primary" : "secondary"; onClicked: ac.use(modelData[0]) } } }

            // On-device model
            Column { visible: ac.usesLocal; width: parent.width; spacing: Theme.s2
                CText { text: "ON THIS DEVICE"; role: "small"; secondary: true; font.letterSpacing: 1.2 }
                SettingRow { label: "On-device AI"
                    hint: !ac.local ? "Checking…" : ac.local.running ? "Running · " + (ac.local.models.join(", ") || "model loaded")
                          : ac.store && ["waiting", "installing"].indexOf(ac.store.state) >= 0 ? "Installing. This can take 20 minutes."
                          : ac.store && ac.store.state === "failed" ? "Couldn't install: " + ac.store.message
                          : ac.store && ac.store.state === "installed" ? "Starting…" : "Not installed (2 GB)"
                    Row { spacing: Theme.s2
                        CButton { visible: ac.owner && !!ac.store && ["available", "failed"].indexOf(ac.store.state) >= 0 && !(ac.local && ac.local.running)
                                  text: "Install"; kind: "primary"
                                  onClicked: Api.post("/apps/store/local-ai/install", {}, function(ok, d) { p.message = ok ? "" : d.detail; ac.refresh() }) }
                        CButton { text: "Check again"; kind: "quiet"; onClicked: ac.refresh() } } }
                SettingRow { label: "Model server"; hint: ac.cfg ? ac.cfg.local_url : ""
                    Row { spacing: Theme.s2; visible: ac.owner
                        Field { id: lurl; width: 300; placeholderText: "http://192.168.1.20:11434/v1" }
                        CButton { text: "Use"; enabled: lurl.text.length > 8
                            onClicked: Api.setSetting("assistant.local_url", lurl.text, function(ok, d) {
                                p.message = ok ? "" : d.detail; if (ok) { lurl.text = ""; ac.refresh() } }) } } }
            }

            // Claude (cloud)
            Column { visible: ac.usesClaude; width: parent.width; spacing: Theme.s2
                CText { text: "CLAUDE"; role: "small"; secondary: true; font.letterSpacing: 1.2 }
                CText { width: parent.width; wrapMode: Text.WordWrap; role: "small"; secondary: true
                        text: "Requests go to Anthropic. Your API key is stored encrypted on this device. " +
                              "To load it without typing, put it in a file called claude-key.txt on the CLOAK-LIVE drive of the USB stick." }
                SettingRow { label: "Key in use"; objectName: "keyInUse"
                    hint: !ac.cfg || !ac.cfg.has_key ? "None saved" : ac.cfg.key_hint || "Saved"
                    Row { spacing: Theme.s2; visible: ac.owner && !!ac.cfg && ac.cfg.has_key
                        CButton { text: ac.fullKey ? "Hide key" : "Show key"
                                  onClicked: { if (ac.fullKey) ac.fullKey = ""; else { kpin.reset(); askPin.open(); kpin.forceActiveFocus() } } }
                        CButton { id: testKey; text: "Test"
                            onClicked: { busy = true; ac.said("", true); Api.post("/assistant/key/check", {}, function(ok, d) { testKey.busy = false; ac.answer(ok, d, "The key works.") }) } }
                        CButton { text: "Remove"; kind: "quiet"
                            onClicked: Api.del("/assistant/key", function() { ac.fullKey = ""; ac.said("", true); ac.refresh() }) } } }
                TextEdit { objectName: "fullKey"; visible: ac.fullKey !== ""; width: parent.width; wrapMode: TextEdit.WrapAnywhere; text: ac.fullKey
                           readOnly: true; selectByMouse: true; color: Theme.textPrimary; selectionColor: Theme.accent; font.family: "monospace"; font.pixelSize: Theme.sizeBody }
                Timer { interval: 60000; running: ac.fullKey !== ""; onTriggered: ac.fullKey = "" }       // not left on a screen in the house
                Row { visible: ac.owner; spacing: Theme.s2; width: parent.width
                    Field { id: key; objectName: "keyField"; width: parent.width - pasteKey.width - saveKey.width - Theme.s2 * 2; secret: true
                            placeholderText: ac.cfg && ac.cfg.has_key ? "Paste a new key to replace it" : "Paste key"; onTextEdited: ac.said("", true) }
                    CButton { id: pasteKey; text: "Paste"; onClicked: { key.text = ""; key.paste(); ac.said("", true) } }
                    CButton { id: saveKey; text: "Check and save"; kind: "primary"; enabled: key.text.trim().length > 10
                        onClicked: { busy = true; ac.said("", true)
                            Api.put("/assistant/key", { api_key: key.text, workspace_id: wsp.visible ? wsp.text : "" }, function(ok, d) {
                                saveKey.busy = false; ac.needsWorkspace = !!(d && d.needs_workspace)
                                if (ok) { key.text = ""; wsp.text = ""; ac.fullKey = "" }
                                ac.answer(ok, d, "The key works and is saved.", "Saved. "); ac.refresh() }) } } }
                // The whole key on several lines, so every character can be compared
                CText { visible: key.shown && key.text !== ""; width: parent.width; wrapMode: Text.WrapAnywhere; font.family: "monospace"; text: key.text }
                CText { visible: key.text !== "" && ac.owner; role: "small"; secondary: true; text: key.text.trim().length + " characters" }
                Field { id: wsp; visible: ac.owner && ac.needsWorkspace; width: parent.width; placeholderText: "Workspace ID, starts with wrkspc_" }
                CText { objectName: "keyResult"; visible: text !== ""; width: parent.width; wrapMode: Text.WordWrap
                        text: ac.result; color: ac.resultGood ? Theme.textPrimary : Theme.warning }
                Popup { id: askPin; parent: Overlay.overlay; anchors.centerIn: parent; modal: true; focus: true; padding: Theme.s5
                    background: Rectangle { color: Theme.raised; radius: Theme.radiusCard; border.width: 1; border.color: Theme.divider }
                    Column { spacing: Theme.s4
                        CText { text: "Enter your PIN to see the key"; role: "heading"; anchors.horizontalCenter: parent.horizontalCenter }
                        PinPad { id: kpin; anchors.horizontalCenter: parent.horizontalCenter
                            onSubmitted: (pin) => Api.post("/assistant/key/show", { pin: pin }, function(ok, d) {
                                kpin.reset(); if (ok) { ac.fullKey = d.api_key; askPin.close() } else kpin.error = d.detail }) } } }
                ChoiceRow { label: "Claude model"
                    hint: "Automatic uses the fastest, cheapest model that suits each question, and a bigger one only when it's needed."
                    Repeater { model: ac.cfg ? ac.cfg.models : []
                        CButton { text: modelData.name.replace("Claude ", ""); enabled: ac.owner
                                  kind: (p.s["assistant.model"] || "auto") === modelData.id ? "primary" : "secondary"
                                  onClicked: p.save("assistant.model", modelData.id) } } }
            }
        } } }

    Component { id: users
        Column { id: uc; spacing: Theme.s3
            property var list: []
            function load() { Api.get("/users", function(ok, d) { if (ok) uc.list = d }) }
            Component.onCompleted: load()
            Heading { text: "Household" }
            Repeater { model: uc.list
                ListRow { width: uc.width; icon: "user"; title: modelData.name; clickable: false
                          detail: modelData.role.charAt(0).toUpperCase() + modelData.role.slice(1)
                          CButton { visible: Api.can("users:admin") && modelData.id !== Api.me.id; text: "Remove"; kind: "quiet"
                                    onClicked: Api.del("/users/" + modelData.id, function(ok, d) { p.message = ok ? "" : d.detail; uc.load() }) } } }
            Row { visible: Api.can("users:admin"); spacing: Theme.s2
                Field { id: nn; width: 200; placeholderText: "Name" }
                Field { id: np; width: 170; placeholderText: "PIN"; secret: true; inputMethodHints: Qt.ImhDigitsOnly | Qt.ImhSensitiveData }
                Repeater { id: roles; model: ["adult", "child", "guest"]
                    CButton { text: modelData; kind: uc.role === modelData ? "primary" : "secondary"; onClicked: uc.role = modelData } }
                CButton { text: "Add"; enabled: nn.text.trim() !== "" && np.text.length >= 4
                    onClicked: Api.post("/users", { name: nn.text, role: uc.role, pin: np.text }, function(ok, d) {
                        p.message = ok ? "" : d.detail; if (ok) { nn.text = ""; np.text = ""; uc.load() } }) } }
            property string role: "adult"
        } }

    Component { id: phones
        Item {
        Flickable { anchors.fill: parent; contentHeight: pc.height; clip: true
        Column { id: pc; width: parent.width; spacing: Theme.s4
            property var pairing: null
            property int secsLeft: 0
            property var list: []
            property var asking: []
            property var link: ({ on: false, relays: 0, connected: 0 })
            function load() {
                Api.get("/phones", function(ok, d) { if (!ok) return
                    if (d.phones.length > pc.list.length && pc.asking.length) pc.pairing = null
                    if (JSON.stringify(d.phones) !== JSON.stringify(pc.list)) pc.list = d.phones     // redrawing would interrupt a tap
                    if (JSON.stringify(d.asking) !== JSON.stringify(pc.asking)) pc.asking = d.asking
                    pc.link = d.link })
            }
            function answer(id, yes) { Api.post("/phones/asking/" + id, { allow: yes }, function(ok, d) {
                p.message = ok ? "" : d.detail; pc.pairing = null; pc.load() }) }
            function setUnlock(id, on, pin) { Api.patch("/phones/" + id, { can_unlock: on, pin: pin }, function(ok, d) {
                upad.reset(); if (ok) unlock.close(); else upad.error = d.detail; pc.load() }) }
            function qr(svg) { return svg ? "data:image/svg+xml;utf8," + encodeURIComponent(svg) : "" }
            Component.onCompleted: load()
            Connections { target: Api; function onEvent(topic) { if (topic.indexOf("phones.") === 0) pc.load() } }
            Timer { running: true; interval: 3000; repeat: true; onTriggered: pc.load() }
            Timer { running: pc.secsLeft > 0; interval: 1000; repeat: true; onTriggered: { pc.secsLeft--; if (pc.secsLeft <= 0) pc.pairing = null } }
            Heading { text: "Phones" }

            // A phone scanned the code: this is the only place it can be let in
            Repeater { model: pc.asking
                Rectangle { width: pc.width; height: ask.height + Theme.s5 * 2; radius: Theme.radiusCard; color: Theme.raised; border.width: 2; border.color: Theme.accent
                    Column { id: ask; x: Theme.s5; y: Theme.s5; width: parent.width - Theme.s5 * 2; spacing: Theme.s3
                        CText { text: "Let “" + modelData.name + "” into CLOAK as " + modelData.user_name + "?"; role: "heading"; width: parent.width; wrapMode: Text.WordWrap }
                        CText { text: modelData.check.slice(0, 3) + " " + modelData.check.slice(3); role: "title"; font.weight: Font.DemiBold; font.letterSpacing: 3 }
                        CText { width: parent.width; wrapMode: Text.WordWrap; secondary: true
                                text: "Allow it only if the phone in your hand shows this same number." }
                        Row { spacing: Theme.s3
                            CButton { text: "Allow"; kind: "primary"; onClicked: pc.answer(modelData.id, true) }
                            CButton { text: "Don't allow"; onClicked: pc.answer(modelData.id, false) } } } } }

            Row { width: parent.width; spacing: Theme.s4
                Column { width: parent.width - awaySwitch.width - Theme.s4; spacing: Theme.s1
                    CText { text: "Use CLOAK on your phone, anywhere" }
                    CText { width: parent.width; wrapMode: Text.WordWrap; secondary: true; role: "small"
                            text: "Tasks, alerts and your home, at home or away. There is nothing to set up: no account and no router changes. Everything is encrypted between your phone and CLOAK, and only phones you allow here can connect." }
                    Row { spacing: Theme.s2; visible: pc.link.on
                        Rectangle { width: 10; height: 10; radius: 5; anchors.verticalCenter: parent.verticalCenter; color: pc.link.relays > 0 ? Theme.good : Theme.warning }
                        CText { role: "small"; text: pc.link.relays > 0 ? "Ready. Reachable in " + pc.link.relays + (pc.link.relays === 1 ? " way" : " independent ways") + "."
                                                                        : "Connecting… CLOAK needs the internet for this." } } }
                Toggle { id: awaySwitch; objectName: "away"; enabled: Api.can("system:admin"); checked: pc.link.on
                         onToggled: (v) => Api.setSetting("phones.away", v, function(ok, d) { p.message = ok ? "" : d.detail; pc.pairing = null; pc.load() }) } }

            Card { visible: pc.link.on && pc.asking.length === 0; width: parent.width; height: Math.max(steps.height, 300) + Theme.s5 * 2
                Row { anchors.fill: parent; spacing: Theme.s6
                    Column { id: steps; width: parent.width - 280 - Theme.s6; spacing: Theme.s3
                        CText { text: "Add a phone for " + (Api.me ? Api.me.name : "you"); role: "heading" }
                        Repeater { model: [
                                { t: "iPhone", steps: ["Tap Show code, then scan it with the Camera and open the link in Safari.", "Tap Share, then Add to Home Screen, then Add.", "Open CLOAK from your Home Screen, tap Scan the code and scan it again.", "Tap Allow here if both numbers match."] },
                                { t: "Android", steps: ["Tap Show code, then scan it with the Camera and open the link in Chrome.", "Tap Allow here if both numbers match.", "In the CLOAK app, open Settings and tap Install."] } ]
                            Column { width: parent.width; spacing: 2
                                CText { text: modelData.t; role: "small"; font.weight: Font.DemiBold }
                                Repeater { model: modelData.steps
                                    CText { width: parent.width; wrapMode: Text.WordWrap; role: "small"; secondary: true; text: (index + 1) + ".  " + modelData } } } }
                        CText { width: parent.width; wrapMode: Text.WordWrap; role: "small"; secondary: true
                                text: "Other people add their own phones: they sign in to CLOAK as themselves first." } }
                    Column { width: 280; spacing: Theme.s2
                        Rectangle { width: 230; height: 230; radius: 12; color: pc.pairing ? "white" : Theme.raised; anchors.horizontalCenter: parent.horizontalCenter
                            Image { anchors.fill: parent; anchors.margins: 10; visible: !!pc.pairing; source: pc.pairing ? pc.qr(pc.pairing.qr_svg) : ""; sourceSize: Qt.size(420, 420); smooth: false }
                            CButton { anchors.centerIn: parent; visible: !pc.pairing; text: "Show code"; kind: "primary"
                                      onClicked: Api.post("/phones/pair", {}, function(ok, d) { if (ok) { pc.pairing = d; pc.secsLeft = d.expires_in } else p.message = d.detail }) } }
                        CText { visible: !!pc.pairing; anchors.horizontalCenter: parent.horizontalCenter; role: "small"; text: pc.pairing ? pc.pairing.secret : "" }
                        CText { visible: !!pc.pairing; anchors.horizontalCenter: parent.horizontalCenter; secondary: true; role: "small"
                                text: "Works once, for " + Math.floor(pc.secsLeft / 60) + ":" + ("0" + pc.secsLeft % 60).slice(-2) } } } }

            CText { text: "Connected phones"; role: "heading" }
            Repeater { model: pc.list
                ListRow { width: pc.width; icon: "bell"; clickable: false; title: modelData.name + " · " + modelData.user_name
                          detail: (modelData.push ? "Notifications on" : "Notifications off") + (modelData.can_unlock ? " · can unlock doors with a PIN" : "") + (modelData.last_seen ? " · last seen " + modelData.last_seen : "")
                          Row { spacing: Theme.s2
                              CButton { visible: modelData.push; text: "Send test"; kind: "quiet"
                                        onClicked: Api.post("/phones/test", { phone_id: modelData.id }, function(ok, d) { p.message = ok ? "Sent to " + modelData.name : d.detail }) }
                              CButton { visible: modelData.away && Api.can("users:admin"); text: modelData.can_unlock ? "Stop unlocking" : "Allow unlocking"; kind: "quiet"
                                        onClicked: { if (modelData.can_unlock) pc.setUnlock(modelData.id, false, ""); else { unlock.phone = modelData; upad.reset(); unlock.open(); upad.forceActiveFocus() } } }
                              CButton { text: "Remove"; kind: "quiet"; onClicked: Api.del("/phones/" + modelData.id, function() { pc.load() }) } } } }
            CText { visible: pc.list.length === 0; text: "No phones yet."; secondary: true }
            CText { visible: pc.list.length > 0; width: parent.width; wrapMode: Text.WordWrap; secondary: true; role: "small"
                    text: "Lost a phone? Tap Remove and it is cut off at once." }
            Item { width: 1; height: Theme.s6 }
        } }
        Sheet { id: unlock; objectName: "unlockSheet"
            property var phone: null
            sheetHeight: 640
            Column { anchors.fill: parent; spacing: Theme.s4
                CText { text: "Let “" + (unlock.phone ? unlock.phone.name : "") + "” unlock doors?"; role: "heading" }
                CText { width: parent.width; wrapMode: Text.WordWrap; secondary: true
                        text: "It can then unlock doors and open garage doors, also from far away. It asks for the person's PIN every time. Enter your PIN to allow it." }
                PinPad { id: upad; anchors.horizontalCenter: parent.horizontalCenter; onSubmitted: (pin) => pc.setUnlock(unlock.phone.id, true, pin) } } }
        } }

    Component { id: updates
        Flickable { contentHeight: uc2.height; clip: true
        Column { id: uc2; width: parent.width; spacing: Theme.s3
            property var u: null
            property string chan: ""
            function load() { Api.get("/system/updates", function(ok, d) { if (ok) { uc2.u = d; if (!chanField.activeFocus) chanField.text = d.channel_url || "" } }) }
            function when(t) { return t ? new Date(t * 1000).toLocaleString(Qt.locale(), "d MMM, h:mm ap") : "" }
            readonly property var st: u ? u.status : null
            readonly property bool busy: !!u && u.busy
            Component.onCompleted: load()
            Timer { interval: uc2.busy ? 2000 : 15000; running: true; repeat: true; onTriggered: uc2.load() }
            Heading { text: "Updates" }

            Card { width: parent.width; height: upCol.height + Theme.s5 * 2
                Column { id: upCol; width: parent.width; spacing: Theme.s2
                    CText { role: "small"; secondary: true; text: "CLOAK " + (uc2.u ? uc2.u.current : "…") }
                    CText { role: "title"; width: parent.width; wrapMode: Text.WordWrap
                            text: uc2.busy ? ({ verifying: "Checking the update…", installing: "Installing " + (uc2.st && uc2.st.version || "") + "…",
                                                restarting: "Restarting CLOAK…", checking: "Making sure everything started…" })[uc2.st ? uc2.st.state : "verifying"] || "Starting the update…"
                                  : uc2.u && uc2.u.available ? "CLOAK " + uc2.u.available.version + " is ready"
                                  : uc2.u && uc2.u.downloading ? "Downloading…" : "You're up to date" }
                    CText { visible: !!(uc2.u && uc2.u.available && !uc2.busy && uc2.u.available.notes); width: parent.width; wrapMode: Text.WordWrap; secondary: true
                            text: uc2.u && uc2.u.available ? uc2.u.available.notes || "" : "" }
                    CText { visible: uc2.busy; width: parent.width; wrapMode: Text.WordWrap; secondary: true; role: "small"
                            text: "The screen goes dark for a moment while CLOAK restarts. If the new version doesn't start properly, CLOAK goes back to this one by itself." }
                    CText { visible: !!(uc2.u && uc2.u.check_error); color: Theme.warning; role: "small"; width: parent.width; wrapMode: Text.WordWrap; text: uc2.u ? uc2.u.check_error || "" : "" }
                    CText { visible: !!(uc2.u && !uc2.u.keys); color: Theme.warning; role: "small"; width: parent.width; wrapMode: Text.WordWrap
                            text: "This CLOAK has no update keys, so it can't check that updates are genuine. Rebuild the image with your key in os/keys/." }
                    Row { spacing: Theme.s2; visible: !uc2.busy && Api.can("system:admin")
                        CButton { visible: !!(uc2.u && uc2.u.available); text: "Install and restart"; kind: "primary"
                                  onClicked: Api.post("/system/updates/install", {}, function(ok, d) { p.message = ok ? d.message : d.detail; uc2.load() }) }
                        CButton { text: "Check now"; onClicked: Api.post("/system/updates/check", {}, function(ok, d) { if (ok) uc2.u = d; else p.message = d.detail }) }
                        CButton { visible: !!(uc2.u && uc2.u.can_rollback); text: "Go back to " + (uc2.u ? uc2.u.rollback_to : ""); kind: "quiet"
                                  onClicked: Api.post("/system/updates/rollback", {}, function(ok, d) { p.message = ok ? "Going back to " + d.version + "…" : d.detail; uc2.load() }) } }
                    CText { visible: !!(uc2.u && uc2.u.checked_at); role: "small"; secondary: true; text: uc2.u ? "Last checked " + uc2.when(uc2.u.checked_at) : "" } } }

            ChoiceRow { label: "Install updates"; hint: "Every update is checked against your signing key before it's installed"
                Repeater { model: [["ask", "Ask me first"], ["night", "Overnight (3 to 5 am)"], ["auto", "Straight away"]]
                    CButton { text: modelData[1]; kind: (Api.settings["updates.mode"] || "ask") === modelData[0] ? "primary" : "secondary"
                              enabled: Api.can("system:admin"); onClicked: Api.setSetting("updates.mode", modelData[0], function(ok, d) { p.message = ok ? "" : d.detail }) } } }
            ChoiceRow { label: "Update channel"; hint: "Where CLOAK looks for new versions, e.g. https://github.com/you/cloak/releases/latest/download/latest.json"
                Field { id: chanField; width: Math.min(620, parent.width - 140); placeholderText: "https://…/latest.json"; enabled: Api.can("system:admin") }
                CButton { text: "Save"; enabled: Api.can("system:admin")
                          onClicked: Api.setSetting("updates.channel_url", chanField.text.trim(), function(ok, d) { p.message = ok ? "Saved" : d.detail; if (ok) Api.post("/system/updates/check", {}, function(ok2, d2) { if (ok2) uc2.u = d2 }) }) } }

            CText { text: "History"; role: "heading"; visible: !!(uc2.u && uc2.u.history.length) }
            Repeater { model: uc2.u ? uc2.u.history : []
                ListRow { width: uc2.width; icon: modelData.result === "installed" ? "check" : "info"; clickable: false
                          title: ({ installed: "Updated to ", rolled_back: "Went back from ", rolled_back_by_hand: "Went back to ", failed: "Couldn't install ", refused: "Refused an update" })[modelData.result] + (modelData.version || "")
                          detail: uc2.when(modelData.at) + (modelData.message ? " · " + modelData.message : modelData.notes ? " · " + modelData.notes.split("\n")[0] : "") } }
            Item { width: 1; height: Theme.s6 }
        } } }

    Component { id: install
        Flickable { contentHeight: ic2.height; clip: true
        Column { id: ic2; objectName: "installCol"; width: parent.width; spacing: Theme.s3
            property var info: null
            property var pick: null
            function load() { Api.get("/system/install", function(ok, d) { if (ok) ic2.info = d }) }
            readonly property var st: info ? info.status : null
            readonly property bool working: !!st && ["erasing", "copying", "finishing", "boot"].indexOf(st.state) >= 0
            Component.onCompleted: load()
            Timer { interval: ic2.working || (ic2.info && ic2.info.busy) ? 2000 : 8000; running: true; repeat: true; onTriggered: ic2.load() }
            Heading { text: "Install on this PC" }
            CText { width: parent.width; wrapMode: Text.WordWrap; secondary: true
                    text: "CLOAK is running from the USB stick. Installing copies it onto this PC's own disk, along with everything you've set up: your household, Wi-Fi, settings and devices. The stick stays as it is." }

            // progress, or the result
            Card { visible: !!ic2.st && ic2.st.state !== "failed" || ic2.working; width: parent.width; height: progCol.height + Theme.s5 * 2
                Column { id: progCol; width: parent.width; spacing: Theme.s2
                    CText { role: "title"; text: !ic2.st ? "" : ic2.st.state === "done" ? "CLOAK is installed" : ({ erasing: "Preparing the disk…", copying: "Copying CLOAK…", finishing: "Bringing your settings across…", boot: "Adding CLOAK to the boot menu…" })[ic2.st.state] || "" }
                    Rectangle { visible: ic2.working; width: parent.width; height: 6; radius: 3; color: Theme.raised
                        Rectangle { height: parent.height; radius: 3; color: Theme.accent; width: parent.width * ((ic2.st && ic2.st.step || 1) / 4) } }
                    CText { visible: ic2.working; secondary: true; width: parent.width; wrapMode: Text.WordWrap
                            text: "This takes a few minutes. Keep the USB stick in and the PC on." }
                    CText { visible: !!ic2.st && ic2.st.state === "done"; secondary: true; width: parent.width; wrapMode: Text.WordWrap
                            text: "Remove the USB stick, then restart. The PC starts CLOAK from its own disk from now on." + (ic2.st && ic2.st.note ? " (" + ic2.st.note + ")" : "") }
                    CButton { visible: !!ic2.st && ic2.st.state === "done"; text: "Restart now"; kind: "primary"
                              onClicked: Api.post("/system/install/restart", {}, function(ok, d) { if (!ok) p.message = d.detail }) } } }
            CText { visible: !!ic2.st && ic2.st.state === "failed"; color: Theme.warning; width: parent.width; wrapMode: Text.WordWrap
                    text: ic2.st ? "The last try didn't work: " + (ic2.st.message || "") : "" }

            CText { visible: !ic2.working && !(ic2.st && ic2.st.state === "done"); text: "Choose a disk"; role: "heading" }
            Repeater { model: ic2.working || (ic2.st && ic2.st.state === "done") || !ic2.info ? [] : ic2.info.disks
                ListRow { width: ic2.width; icon: "disk"; clickable: modelData.can_install && Api.can("system:admin")
                          title: modelData.model + " · " + modelData.size_text + " · " + modelData.connection
                          detail: !modelData.can_install ? modelData.why_not
                                  : modelData.has_windows ? "Has Windows on it now" : modelData.has_data ? "Has files on it now" : "Empty"
                          onClicked: { ic2.pick = modelData; confirmSheet.open() } } }
            CText { visible: !!ic2.info && ic2.info.disks.length === 0; secondary: true; text: "No disks found." }
            CText { visible: !Api.can("system:admin"); secondary: true; role: "small"; text: "Only the household's admin can install CLOAK." }
            Item { width: 1; height: Theme.s6 }

            Popup { id: confirmSheet; objectName: "confirmErase"; parent: Overlay.overlay; anchors.centerIn: parent; modal: true; width: 560; padding: Theme.s5
                background: Rectangle { color: Theme.raised; radius: Theme.radiusCard; border.width: 1; border.color: Theme.divider }
                Column { width: parent.width; spacing: Theme.s4
                    CText { role: "heading"; width: parent.width; wrapMode: Text.WordWrap
                            text: ic2.pick ? "Erase " + ic2.pick.model + " (" + ic2.pick.size_text + ")?" : "" }
                    CText { width: parent.width; wrapMode: Text.WordWrap
                            text: ic2.pick && ic2.pick.has_windows ? "Windows and everything else on this disk will be deleted for good. Back up anything you want to keep first."
                                  : "Everything on this disk will be deleted for good." }
                    Row { spacing: Theme.s3
                        Toggle { id: sure; checked: false }
                        CText { anchors.verticalCenter: parent.verticalCenter; text: "I understand this disk will be erased" } }
                    Row { spacing: Theme.s2; anchors.right: parent.right
                        CButton { text: "Cancel"; onClicked: { sure.checked = false; confirmSheet.close() } }
                        CButton { text: "Erase and install"; kind: "primary"; enabled: sure.checked
                                  onClicked: Api.post("/system/install", { disk: ic2.pick.path, size: ic2.pick.size }, function(ok, d) {
                                      sure.checked = false; confirmSheet.close(); p.message = ok ? "" : d.detail; ic2.load() }) } } } }
        } } }

    Component { id: inputPage
        Flickable { contentHeight: inc.height; clip: true
        Column { id: inc; width: parent.width; spacing: Theme.s3
            property var info: null
            Component.onCompleted: Api.get("/system/input", function(ok, d) { if (ok) inc.info = d })
            Timer { interval: 3000; running: true; repeat: true; onTriggered: Api.get("/system/input", function(ok, d) { if (ok) inc.info = d }) }
            Heading { text: "Keyboard, mouse and touch" }
            CText { width: parent.width; wrapMode: Text.WordWrap; secondary: true
                    text: "CLOAK works by touch, mouse and keyboard, and switches by itself: move the mouse and the pointer appears, touch the screen and it hides. Plug devices in or out at any time." }
            CText { text: "Connected now"; role: "heading" }
            Repeater { model: inc.info ? inc.info.devices : []
                ListRow { width: inc.width; clickable: false; icon: modelData.kind === "keyboard" ? "keyboard" : modelData.kind === "touchscreen" ? "display" : "apps"
                          title: modelData.name; detail: ({ keyboard: "Keyboard", mouse: "Mouse", touchpad: "Touchpad", touchscreen: "Touchscreen" })[modelData.kind] } }
            CText { visible: !!inc.info && inc.info.devices.length === 0; secondary: true; text: "No keyboard, mouse or touchscreen found." }
            CText { text: "Touch test"; role: "heading" }
            CText { visible: !!inc.info && !inc.info.touchscreen; width: parent.width; wrapMode: Text.WordWrap; color: Theme.warning
                    text: "CLOAK doesn't see a touch screen. HDMI and DisplayPort carry only the picture: touch needs its own USB cable from the screen's touch port to this computer. If that's plugged in, try another cable (some only charge) or another USB port." }
            Rectangle { id: pad; objectName: "touchTest"; width: parent.width; height: 140; radius: Theme.radiusControl; color: Theme.raised
                property int count: 0
                property point at: Qt.point(0, 0)
                CText { anchors.centerIn: parent; secondary: pad.count === 0
                        text: pad.count === 0 ? "Touch here with a finger" : "Touch works (" + pad.count + (pad.count === 1 ? " touch)" : " touches)") + ". The dot should be under your finger." }
                Rectangle { visible: pad.count > 0; x: pad.at.x - 12; y: pad.at.y - 12; width: 24; height: 24; radius: 12; color: "transparent"; border.width: 2; border.color: Theme.accent }
                PointHandler { id: finger; acceptedDevices: PointerDevice.TouchScreen
                               onActiveChanged: if (active) { pad.count++; pad.at = point.position }
                               onPointChanged: if (active) pad.at = point.position } }
            ChoiceRow { label: "On-screen keyboard"; hint: "Automatic: comes up when you tap a text field, in Chrome and other apps too. Tap outside to close it"
                Repeater { model: [["auto", "Automatic"], ["always", "Always"], ["never", "Never"]]
                    CButton { text: modelData[1]; kind: (Api.settings["input.onscreen_keyboard"] || "auto") === modelData[0] ? "primary" : "secondary"
                              onClicked: Api.setSetting("input.onscreen_keyboard", modelData[0], function(ok, d) { p.message = ok ? "" : d.detail }) } } }
            CText { text: "Shortcuts"; role: "heading" }
            Repeater { model: [["Esc", "Back, or close what's open"], ["Tab, Shift+Tab", "Move between buttons and fields"], ["Enter or Space", "Press the highlighted button"],
                               ["Ctrl+Home", "Home screen"], ["Ctrl+Space", "Ask the assistant"], ["Ctrl+,", "Settings"], ["Ctrl+Shift+A", "All apps"],
                               ["Right-click", "Edit the home screen and widgets (like a long press)"], ["Mouse wheel", "Scroll"]]
                Row { width: inc.width; spacing: Theme.s4; height: 36
                    Rectangle { width: 170; height: 30; radius: 8; color: Theme.raised; anchors.verticalCenter: parent.verticalCenter
                        CText { anchors.centerIn: parent; text: modelData[0]; role: "small"; font.weight: Font.Medium } }
                    CText { anchors.verticalCenter: parent.verticalCenter; text: modelData[1]; secondary: true } } }
            Item { width: 1; height: Theme.s6 }
        } } }

    Component { id: developer
        Column { id: dc; spacing: Theme.s3
            property var proposals: []
            property var exts: []
            property bool building: false
            readonly property bool on: p.s["developer.ai_changes"] === true
            readonly property bool owner: Api.can("users:admin")
            function load() {
                if (Api.can("system:admin")) Api.get("/developer/proposals", function(ok, d) { if (ok) dc.proposals = d })
                Api.get("/developer/extensions", function(ok, d) { if (ok) dc.exts = d })
            }
            Component.onCompleted: load()
            Connections { target: Api; function onEvent(topic) { if (topic.indexOf("developer.") === 0 || topic === "extensions.changed") dc.load() } }

            Heading { text: "Developer" }
            CText { width: parent.width; wrapMode: Text.WordWrap; secondary: true
                    text: "Ask the assistant for a new feature and it writes it as an extension: a dashboard widget and, if needed, " +
                          "a small service. CLOAK checks the code, you review it, and it installs only after you enter your PIN. " +
                          "Extensions can't change the system itself, and every install can be rolled back." }
            SettingRow { label: "Let the assistant build features"; hint: dc.owner ? "Uses the AI chosen in Assistant settings" : "Only the owner can change this"
                Toggle { enabled: dc.owner; checked: dc.on; onToggled: (v) => p.save("developer.ai_changes", v) } }

            Row { visible: dc.on && Api.can("system:admin"); spacing: Theme.s2; width: parent.width
                Field { id: req; width: parent.width - buildBtn.width - Theme.s2
                        placeholderText: "Describe a feature, e.g. a widget showing which bin goes out this week" }
                CButton { id: buildBtn; text: dc.building ? "Writing…" : "Build"; kind: "primary"; busy: dc.building
                          enabled: req.text.trim().length >= 5
                    onClicked: { dc.building = true; p.message = ""
                        Api.post("/developer/proposals", { request: req.text }, function(ok, d) {
                            dc.building = false
                            if (ok) { req.text = ""; dc.load(); review.show(d.id) } else p.message = d.detail }) } } }
            CText { visible: dc.on && p.s["assistant.provider"] === "local"; role: "small"; color: Theme.warning; width: parent.width
                    wrapMode: Text.WordWrap
                    text: "The on-device model is small and often writes code that fails CLOAK's checks. Claude is much better at this." }

            CText { visible: dc.proposals.length > 0; text: "WAITING FOR REVIEW"; role: "small"; secondary: true; font.letterSpacing: 1.2 }
            Repeater { model: dc.proposals
                ListRow { width: dc.width; icon: modelData.ok ? "check" : "info"
                          title: (modelData.manifest.name || "Untitled") + (modelData.replaces ? " · update from " + modelData.replaces : "")
                          detail: modelData.ok ? "Passed CLOAK's checks · " + modelData.request : "Failed checks: " + modelData.problems[0]
                          onClicked: review.show(modelData.id)
                          CButton { text: "Review"; onClicked: review.show(modelData.id) } } }

            CText { visible: dc.exts.length > 0; text: "INSTALLED"; role: "small"; secondary: true; font.letterSpacing: 1.2 }
            Repeater { model: dc.exts
                ListRow { width: dc.width; icon: "assistant"; clickable: false
                          title: modelData.name + " " + modelData.version + (modelData.enabled ? "" : " (off)")
                          detail: modelData.description
                    Row { spacing: Theme.s1; visible: dc.owner
                        CButton { visible: !!modelData.previous; text: "Roll back"; kind: "quiet"
                                  onClicked: pinSheet.ask("Roll back " + modelData.name + " to " + modelData.previous, "/developer/extensions/" + modelData.id + "/rollback") }
                        CButton { text: modelData.enabled ? "Turn off" : "Turn on"; kind: "quiet"
                                  onClicked: modelData.enabled ? Api.post("/developer/extensions/" + modelData.id + "/disable", {}, function() { dc.load() })
                                                               : pinSheet.ask("Turn on " + modelData.name, "/developer/extensions/" + modelData.id + "/enable") }
                        CButton { text: "Remove"; kind: "quiet"
                                  onClicked: pinSheet.ask("Remove " + modelData.name, "/developer/extensions/" + modelData.id + "/remove") } } } }
            CButton { visible: dc.exts.length > 0; text: "Restart CLOAK screen"; kind: "quiet"
                      onClicked: Api.post("/developer/restart-shell", {}) }
        } }

    Component { id: power
        Column { spacing: Theme.s3
            Heading { text: "Power" }
            SettingRow { label: "Sleep"; hint: "Rests the screen. CLOAK keeps running, so lights, alerts and your phone still work"
                CButton { text: "Sleep now"; onClicked: p.sleepNow() } }
            SettingRow { label: "Restart"; hint: "Takes about a minute"
                CButton { text: "Restart"; onClicked: { off.action = "restart"; off.open() } } }
            SettingRow { label: "Power off"; hint: "Turn it on again with the button on the device"
                CButton { text: "Power off"; onClicked: { off.action = "poweroff"; off.open() } } }
            CText { width: parent.width; wrapMode: Text.WordWrap; secondary: true; role: "small"
                    text: "While it's off, automations, reminders and the phone app don't work." }
            Popup { id: off; objectName: "powerConfirm"; parent: Overlay.overlay; anchors.centerIn: parent; modal: true; width: 420; padding: Theme.s5
                property string action: "poweroff"
                background: Rectangle { color: Theme.raised; radius: Theme.radiusCard; border.width: 1; border.color: Theme.divider }
                Column { width: parent.width; spacing: Theme.s4
                    CText { text: off.action === "restart" ? "Restart CLOAK?" : "Power off CLOAK?"; role: "heading" }
                    Row { spacing: Theme.s2; anchors.right: parent.right
                        CButton { text: "Cancel"; onClicked: off.close() }
                        CButton { objectName: "powerYes"; text: off.action === "restart" ? "Restart now" : "Turn off now"; kind: "primary"
                                  onClicked: Api.post("/system/power", { action: off.action }, function(ok, d) { off.close(); p.message = ok ? "Goodbye…" : d.detail }) } } } }
        } }

    Component { id: about
        Column { id: abc; spacing: Theme.s3
            property var st: null
            Component.onCompleted: Api.get("/system/status", function(ok, d) { if (ok) abc.st = d })
            Heading { text: "About CLOAK" }
            SettingRow { label: "Version"; CText { text: abc.st ? abc.st.version : ""; secondary: true } }
            SettingRow { label: "Signed in as"; CText { text: Api.me ? Api.me.name + " (" + Api.me.role + ")" : ""; secondary: true } }
            SettingRow { label: "Network"; CText { secondary: true
                text: !abc.st ? "" : !abc.st.network.available ? abc.st.network.reason : abc.st.network.value.online ? "Online" : "Offline" } }
            CButton { text: "Sign out"; onClicked: Api.signOut() }
        } }

    // Review an AI-written extension before installing it.
    Sheet {
        id: review
        sheetHeight: p.height * 0.9
        property var prop: null
        property int fileIndex: 0
        function show(id) { Api.get("/developer/proposals/" + id, function(ok, d) { if (ok) { review.prop = d; review.fileIndex = 0; rpin.reset(); review.open() } }) }
        readonly property var names: prop ? Object.keys(prop.files) : []
        Item {
            anchors.fill: parent
            visible: review.prop !== null
            Column {
                id: info; width: parent.width - 300; spacing: Theme.s2
                CText { text: review.prop ? review.prop.manifest.name + " " + review.prop.manifest.version : ""; role: "title" }
                CText { text: review.prop ? (review.prop.summary || review.prop.manifest.description) : ""; width: parent.width; wrapMode: Text.WordWrap }
                CText { text: review.prop ? "Asked by " + review.prop.author + ": “" + review.prop.request + "” · written " + (review.prop.source === "local" ? "on this device" : "by Claude") : ""
                        role: "small"; secondary: true; width: parent.width; wrapMode: Text.WordWrap }
                CText { visible: review.prop && review.prop.problems.length > 0; color: Theme.critical; role: "small"; width: parent.width; wrapMode: Text.WordWrap
                        text: review.prop ? "Failed CLOAK's checks — can't be installed:\n• " + review.prop.problems.join("\n• ") : "" }
                CText { visible: review.prop && review.prop.ok; color: Theme.good; role: "small"; width: parent.width; wrapMode: Text.WordWrap
                        text: review.prop ? "Passed CLOAK's checks. " + review.prop.notes.join(". ") + ". Read the code: checks can't judge what it does." : "" }
                Row { spacing: Theme.s1
                    Repeater { model: review.names
                        CButton { text: modelData; kind: index === review.fileIndex ? "primary" : "secondary"; onClicked: review.fileIndex = index } } }
            }
            Rectangle {
                anchors.top: info.bottom; anchors.topMargin: Theme.s3; anchors.bottom: parent.bottom
                width: info.width; radius: Theme.radiusControl; color: Theme.background
                Flickable { id: code; anchors.fill: parent; anchors.margins: Theme.s3; clip: true
                    contentWidth: codeText.implicitWidth; contentHeight: codeText.implicitHeight
                    Text { id: codeText; color: Theme.textPrimary; font.family: "monospace"; font.pixelSize: 13
                           text: review.prop && review.names.length ? review.prop.files[review.names[review.fileIndex]] : "" } }
            }
            Column {
                anchors.right: parent.right; width: 280; spacing: Theme.s3
                CText { text: review.prop && review.prop.ok ? "Enter your PIN to install" : "This proposal can't be installed"
                        anchors.horizontalCenter: parent.horizontalCenter; secondary: true }
                PinPad { id: rpin; anchors.horizontalCenter: parent.horizontalCenter; enabled: review.prop && review.prop.ok
                    onSubmitted: (pin) => Api.post("/developer/proposals/" + review.prop.id + "/install", { pin: pin }, function(ok, d) {
                        if (ok) { review.close(); p.message = d.id + " " + d.version + " installed. Add its widget from the home screen (press and hold)." }
                        else { rpin.error = d.detail; rpin.reset() } }) }
                CButton { text: "Discard"; kind: "quiet"; anchors.horizontalCenter: parent.horizontalCenter
                          onClicked: Api.del("/developer/proposals/" + review.prop.id, function() { review.close() }) }
            }
        }
    }

    // PIN confirmation for rollback, turning on and removing extensions.
    Sheet {
        id: pinSheet
        sheetHeight: 560
        property string label: ""
        property string path: ""
        function ask(l, pth) { label = l; path = pth; spin.reset(); open() }
        Column { anchors.horizontalCenter: parent.horizontalCenter; spacing: Theme.s4
            CText { text: pinSheet.label; role: "heading"; anchors.horizontalCenter: parent.horizontalCenter }
            PinPad { id: spin; anchors.horizontalCenter: parent.horizontalCenter
                onSubmitted: (pin) => Api.post(pinSheet.path, { pin: pin }, function(ok, d) {
                    if (ok) pinSheet.close(); else { spin.error = d.detail; spin.reset() } }) } }
    }
}
