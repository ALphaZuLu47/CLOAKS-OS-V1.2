import QtQuick
import "../design"
import "../client"

// Settings › Wallpaper: browse, search, download, and choose one for the home screen, after dark, or the resting screen.
Item {
    id: p
    signal pickFile()
    signal said(string message)
    property var lib: null
    property string target: "home"               // home | night | sleep
    property string shelf: ""                     // "" = the front page, a category, or one of the groups below
    property string tone: "all"
    property var results: null                    // search results, or null
    property bool searching: false
    property string source: "photos"
    property var getting: ({})                    // ids being fetched
    readonly property var s: Api.settings
    readonly property string key: target === "sleep" ? "appearance.sleep_wallpaper" : target === "night" ? "appearance.wallpaper_night" : "appearance.wallpaper"
    readonly property string current: s[key] || (target === "sleep" ? "black" : target === "night" ? "" : "none")
    readonly property var presets: Api.looks ? Api.looks.wallpapers : []
    function load() { Api.get("/system/walls", function(ok, d) { if (ok) p.lib = d; else p.said(d.detail) }) }
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic, d) {
        if (topic === "wallpaper.progress") { var l = Object.assign({}, p.lib); l.job = d.finished ? null : d; p.lib = l; if (d.finished) { p.load(); if (d.error) p.said(d.done + " of " + d.of + " saved. " + d.error) } }
        else if (topic === "system.setting.changed" && d.key.indexOf("appearance.") === 0) later.restart() } }
    Timer { id: later; interval: 400; onTriggered: p.load() }
    function preset(id) { return presets.filter(function(x) { return x.id === id })[0] || null }
    function picture(id) { return Api.base + "/system/walls/preview?id=" + encodeURIComponent(id) + "&token=" + encodeURIComponent(Api.token) }
    function use(id) { Api.setSetting(key, id, function(ok, d) { if (!ok) p.said(d.detail); else p.said("") }) }
    function take(it) {                            // a library picture: fetch it if it isn't here, then use it
        if (it.photo) { use(it.photo); return }
        var g = Object.assign({}, getting); g[it.id] = true; getting = g
        Api.post("/system/walls/get", { id: it.id }, function(ok, d) {
            var g = Object.assign({}, p.getting); delete g[it.id]; p.getting = g
            if (!ok) { p.said(d.detail); return }
            if (p.results) p.results = p.results.map(function(x) { return x.id === it.id ? Object.assign({}, x, { photo: d.photo }) : x })
            p.use(d.photo); p.load()
        })
    }
    function search() {
        var q = field.text.trim(); field.focus = false
        if (q.length < 2) { results = null; return }
        searching = true; p.said("")
        Api.get("/system/walls/search?source=" + source + "&q=" + encodeURIComponent(q), function(ok, d) { p.searching = false; if (ok) { p.results = d; p.shelf = "search" } else p.said(d.detail) })
    }
    readonly property var shelves: [["", "Browse"], ["cloak", "CLOAK"], ["live", "Live"], ["adaptive", "Adaptive"], ["colour", "Colors"]]
        .concat(lib ? lib.categories.map(function(c) { return [c.id, c.name] }) : []).concat([["mine", "On this device"]])
    // What the grid shows: {id, photo, title, by, look: "preset"|"library"|"mine"}
    readonly property var shown: {
        if (!lib) return []
        var o = []
        if (shelf === "search") o = (results || []).map(function(x) { return Object.assign({ look: "library" }, x) })
        else if (shelf === "mine") o = lib.mine.map(function(m) { return { id: m.id, photo: m.id, title: m.title || "Your photo", by: m.credit, look: "mine" } })
        else if (["cloak", "live", "adaptive", "colour"].indexOf(shelf) >= 0) o = presets.filter(function(x) { return x.group === p.shelf || (p.shelf === "adaptive" && x.adaptive) }).map(function(x) { return { id: x.id, title: x.name, by: "", look: "preset" } })
        else if (shelf !== "") o = lib.items.filter(function(x) { return x.cat === shelf }).map(function(x) { return Object.assign({ look: "library" }, x) })
        else {                                    // the front page: the CLOAK ones, then one from every shelf in turn
            o = presets.filter(function(x) { return !!x.live }).slice(0, 4).map(function(x) { return { id: x.id, title: x.name, by: "", look: "preset" } })
            var by = lib.categories.map(function(c) { return lib.items.filter(function(x) { return x.cat === c.id }) })
            for (var i = 0; i < 40; i++) by.forEach(function(l) { if (l[i]) o.push(Object.assign({ look: "library" }, l[i])) })
        }
        if (tone !== "all" && shelf !== "mine") o = o.filter(function(x) { return !x.tone || x.tone === p.tone })
        return o
    }

    component Thumb: Item {
        id: th
        property var it: null
        property bool chosen: false
        property bool busy: false
        signal clicked()
        readonly property var pre: it && it.look === "preset" ? p.preset(it.id) : null
        Rectangle { anchors.fill: parent; radius: Theme.radiusTile; color: Theme.tile; clip: true
            gradient: th.pre && th.pre.stops ? blend : null
            Gradient { id: blend; GradientStop { position: 0; color: th.pre && th.pre.stops ? th.pre.stops[0] : "black" } GradientStop { position: 0.55; color: th.pre && th.pre.stops ? th.pre.stops[1] : "black" } GradientStop { position: 1; color: th.pre && th.pre.stops ? th.pre.stops[th.pre.stops.length - 1] : "black" } } }
        Pic { visible: !(th.pre && th.pre.stops); anchors.fill: parent; behind: Theme.card; shade: true
              source: !th.it ? "" : th.it.look === "mine" ? Api.wallpaperUrl(th.it.id) : th.pre && !th.pre.live ? "" : p.picture(th.it.id) }
        CText { x: 10; anchors.bottom: parent.bottom; anchors.bottomMargin: 7; width: parent.width - 44; text: th.it ? th.it.title : ""; color: "#FFFFFF"; font.pixelSize: Theme.sizeSmall; font.weight: Font.DemiBold; style: Text.Raised; styleColor: "#80000000" }
        Rectangle { visible: !!th.it && ((th.it.look === "library" && !!th.it.photo) || th.chosen); width: 26; height: 26; radius: 13; color: th.chosen ? Theme.accent : "#B3000000"; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 8
            Icon { anchors.centerIn: parent; size: 16; name: "check"; on: th.chosen ? Theme.accent : "#000000" } }
        Rectangle { visible: th.busy; anchors.fill: parent; radius: Theme.radiusTile; color: "#A0000000"; CText { anchors.centerIn: parent; text: "Getting it…"; color: "#FFFFFF" } }
        Rectangle { anchors.fill: parent; radius: Theme.radiusTile; color: "transparent"; border.width: th.chosen ? 3 : 0; border.color: Theme.accent }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: th.clicked() }
    }

    Flickable {
        id: f
        anchors.fill: parent; clip: true; contentHeight: col.height + Theme.s5; boundsBehavior: Flickable.StopAtBounds
        Column {
            id: col; width: f.width; spacing: Theme.s3
            Item { width: parent.width; height: 52
                CText { text: "Wallpaper"; role: "heading"; anchors.verticalCenter: parent.verticalCenter }
                SegBar { anchors.right: parent.right; value: p.target; model: [["home", "Home screen"], ["night", "After dark"], ["sleep", "Resting screen"]]; onChosen: (v) => p.target = v } }
            CText { width: parent.width; wrapMode: Text.WordWrap; secondary: true
                    text: p.target === "home" ? "Tap a picture to use it. Ones from a library are saved on this device the first time." : p.target === "night" ? "This one takes over from sunset to sunrise. Leave it off to keep the same one all day." : "Shown behind the clock while CLOAK rests. Black is easiest on the screen and on sleepers." }
            Flow { width: parent.width; spacing: Theme.s2; visible: p.target !== "home"
                CButton { visible: p.target === "night"; text: "Same all day"; kind: p.current === "" ? "primary" : "secondary"; onClicked: p.use("") }
                CButton { visible: p.target === "sleep"; text: "Black"; kind: p.current === "black" ? "primary" : "secondary"; onClicked: p.use("black") }
                CButton { visible: p.target === "sleep"; text: "Same as home screen"; kind: p.current === "same" ? "primary" : "secondary"; onClicked: p.use("same") }
                CButton { visible: p.target === "sleep"; text: "See it now"; icon: "moon"; onClicked: p.rest() } }

            // ---- used lately ----
            CText { visible: recent.count > 0; text: "Recent"; font.weight: Font.DemiBold }
            ListView { id: recent; width: parent.width; height: count ? 78 : 0; orientation: ListView.Horizontal; spacing: Theme.s2; clip: true; boundsBehavior: Flickable.StopAtBounds
                model: p.lib ? p.lib.recent : []
                delegate: Thumb { width: 124; height: 78; it: ({ id: modelData, title: modelData.indexOf("photo:") === 0 ? ((p.lib.mine.filter(function(m) { return m.id === modelData })[0] || {}).title || "") : (p.preset(modelData) || {}).name || "", look: modelData.indexOf("photo:") === 0 ? "mine" : "preset" })
                                  chosen: p.current === modelData; onClicked: p.use(modelData) } }

            // ---- find ----
            Row { width: parent.width; spacing: Theme.s2; topPadding: Theme.s2
                Field { id: field; width: parent.width - from.width - go.width - Theme.s2 * 2; placeholderText: p.source === "space" ? "Search NASA, e.g. nebula" : p.source === "art" ? "Search paintings, e.g. Monet" : "Search photos, e.g. foggy forest"; onAccepted: p.search() }
                SegBar { id: from; size: 44; value: p.source; model: [["photos", "Photos"], ["space", "Space"], ["art", "Art"]]; onChosen: (v) => { p.source = v; if (field.text.trim().length > 1) p.search() } }
                CButton { id: go; height: 52; icon: "search"; text: p.searching ? "Looking…" : "Search"; kind: "primary"; onClicked: p.search() } }
            ListView { id: chips; width: parent.width; height: 44; orientation: ListView.Horizontal; spacing: Theme.s1; clip: true; boundsBehavior: Flickable.StopAtBounds
                model: (p.results ? [["search", "Results"]] : []).concat(p.shelves)
                property real keep: 0
                onContentXChanged: if (moving) keep = contentX
                onModelChanged: contentX = keep              // stay put when the list is refreshed
                delegate: CButton { height: 44; text: modelData[1]; kind: p.shelf === modelData[0] ? "primary" : "secondary"; onClicked: { chips.keep = chips.contentX; p.shelf = modelData[0] } } }
            Item { width: parent.width; height: 44; visible: ["", "search"].indexOf(p.shelf) >= 0 || p.shown.some(function(x) { return x.look === "library" })
                SegBar { size: 36; value: p.tone; model: [["all", "All"], ["dark", "Dark"], ["light", "Light"]]; visible: p.shelf !== "search"; onChosen: (v) => p.tone = v }
                CButton { id: all; anchors.right: parent.right; height: 42; visible: p.lib && p.lib.categories.some(function(c) { return c.id === p.shelf }); readonly property var job: p.lib ? p.lib.job : null
                          readonly property int missing: visible ? p.lib.items.filter(function(x) { return x.cat === p.shelf && !x.photo }).length : 0
                          text: job ? "Saving " + job.done + " of " + job.of : missing ? "Save all " + p.lib.items.filter(function(x) { return x.cat === p.shelf }).length + " on this device" : "All saved here"; enabled: !job && missing > 0
                          onClicked: Api.post("/system/walls/get-all", { category: p.shelf }, function(ok, d) { if (!ok) p.said(d.detail); else p.load() }) } }
            CText { visible: p.shelf === "search" && p.results !== null && p.results.length === 0; text: "Nothing found. Try one or two simple words."; secondary: true }
            CText { visible: p.shelf === "mine" && p.shown.length === 0; text: "Pictures you save or add show up here."; secondary: true }
            Grid { id: g; width: parent.width; columns: width > 900 ? 5 : 4; spacing: Theme.s2
                // The page grows as it is scrolled, so opening it stays quick
                property int most: 24
                Connections { target: p; function onShelfChanged() { g.most = 24 } function onToneChanged() { g.most = 24 } }
                Repeater { model: p.shown.slice(0, g.most)
                    Thumb { width: (g.width - Theme.s2 * (g.columns - 1)) / g.columns; height: width * 0.625; it: modelData; busy: !!p.getting[modelData.id]
                            chosen: p.current === (modelData.photo || modelData.id); onClicked: modelData.look === "library" ? p.take(modelData) : p.use(modelData.id) } } }
            CButton { visible: p.shown.length > g.most; anchors.horizontalCenter: parent.horizontalCenter; text: "Show more"; onClicked: g.most += 24 }

            Rectangle { width: parent.width; height: 1; color: Theme.divider }
            readonly property var mine: p.lib ? p.lib.mine.filter(function(m) { return m.id === p.current })[0] || null : null
            CText { visible: !!col.mine && col.mine.title !== ""; width: parent.width; wrapMode: Text.WordWrap; secondary: true
                    text: col.mine ? "In use: " + col.mine.title + (col.mine.credit ? ", by " + col.mine.credit : "") + (col.mine.licence ? " (" + col.mine.licence + ")" : "") : "" }
            Row { spacing: Theme.s2
                CButton { text: "Photo from a USB drive"; icon: "image"; onClicked: p.pickFile() }
                CButton { visible: !!col.mine; text: "Delete from this device"; icon: "trash"; kind: "quiet"; onClicked: Api.del("/system/wallpapers/" + p.current.slice(6), function() { p.load() }) } }
            Item { width: parent.width; height: 60; CText { text: p.target === "sleep" ? "Darken it while resting" : "Darken it, so words stay easy to read"; anchors.verticalCenter: parent.verticalCenter }
                CSlider { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; width: 300; from: 0; to: p.target === "sleep" ? 85 : 80; readonly property string k: p.target === "sleep" ? "appearance.sleep_dim" : "appearance.wallpaper_dim"
                          value: p.s[k] !== undefined ? p.s[k] : 25; onReleased: (v) => Api.setSetting(k, v) } }
            Item { width: parent.width; height: 60; CText { text: "Photos drift slowly, like a film"; anchors.verticalCenter: parent.verticalCenter }
                Toggle { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; checked: p.s["appearance.wallpaper_motion"] === true; onToggled: (v) => Api.setSetting("appearance.wallpaper_motion", v) } }
            Item { width: parent.width; height: 60
                CText { text: "Change it by itself"; anchors.verticalCenter: parent.verticalCenter; anchors.verticalCenterOffset: -9 } CText { text: "Uses the pictures on this device"; secondary: true; font.pixelSize: Theme.sizeSmall + 1; anchors.verticalCenter: parent.verticalCenter; anchors.verticalCenterOffset: 12 }
                SegBar { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; size: 40; value: p.s["appearance.wallpaper_shuffle"] || "off"; model: [["off", "Off"], ["hour", "Every hour"], ["day", "Every day"]]; onChosen: (v) => Api.setSetting("appearance.wallpaper_shuffle", v) } }
            CText { width: parent.width; wrapMode: Text.WordWrap; muted: true; font.pixelSize: Theme.sizeSmall; text: "Photos from Wikimedia Commons, space pictures from NASA, paintings from the Art Institute of Chicago. All free to use; the maker is named when a picture is in use." + (p.lib ? " " + p.lib.megabytes + " MB on this device." : "") }
        }
    }
    signal rest()
}
