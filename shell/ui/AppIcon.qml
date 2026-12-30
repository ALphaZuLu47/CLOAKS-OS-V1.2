import QtQuick
import "AppGlyphs.js" as G
import "../design"
import "../client"

// An app's icon.
// CLOAK's own apps: original artwork on a tile whose shape and material follow the
// theme's style, in each app's signature colour. Calendar, Clock and Weather are live.
// Other companies' apps (official: true): their own icon, untouched.
Item {
    id: ic
    property string appId: ""
    property bool official: false
    property string label: ""
    property int size: 88
    width: size; height: size

    readonly property string style: Theme.cardStyle
    readonly property var hues: ({
        "cloak.home": ["#FFB547", "#F06A1D"], "cloak.media": ["#FF5A7A", "#D61F45"], "cloak.podcasts": ["#C77DFF", "#7B2FD8"],
        "cloak.calendar": ["#FF5A4F", "#E0322A"], "cloak.timers": ["#3A3F4B", "#15171C"], "cloak.weather": ["#5CC8FF", "#2D6BEA"],
        "cloak.tasks": ["#4ADE80", "#16A34A"], "cloak.notes": ["#FFD84D", "#F0A800"], "cloak.assistant": ["#A78BFA", "#5B3FD9"],
        "cloak.settings": ["#AEB4BF", "#5B616E"], "cloak.desktop": ["#7C83FF", "#3F3FC9"], "launcher": ["#AEB4BF", "#5B616E"],
        "cloak.notifications": ["#FF8F6B", "#E8553A"], "cloak.live": ["#3FD9C4", "#0B7FA8"] })
    readonly property var pair: hues[appId] || [Theme.accent, Theme.accent]
    readonly property color hue: Qt.color(pair[0])
    readonly property var glyphs: ({ "cloak.home": "home", "cloak.live": "live", "cloak.media": "media", "cloak.podcasts": "podcasts", "cloak.tasks": "tasks",
        "cloak.notes": "notes", "cloak.assistant": "assistant", "cloak.settings": "settings", "cloak.desktop": "desktop",
        "launcher": "apps", "cloak.notifications": "bell" })

    // Per style: is the icon a mono line (theme colours) or a coloured tile?
    readonly property bool mono: ["outline", "neon", "luxe", "terminal"].indexOf(style) >= 0
    readonly property bool whiteGlyph: !mono && style !== "brutal"
    readonly property color glyphColor: style === "luxe" || style === "terminal" ? Theme.accent
                                      : style === "outline" || style === "neon" ? hue
                                      : style === "brutal" ? "#111111" : "#FFFFFF"
    readonly property real radius: style === "bubbly" ? size / 2 : (style === "brutal" || style === "terminal") ? size * 0.06
                                 : style === "luxe" ? size * 0.14 : style === "soft" ? size * 0.32 : size * 0.24
    function lighten(c, f) { return Qt.rgba(c.r + (1 - c.r) * f, c.g + (1 - c.g) * f, c.b + (1 - c.b) * f, 1) }

    // ---------------- official icon (third-party apps) ----------------
    Image {
        id: official
        visible: ic.official && status === Image.Ready
        anchors.fill: parent
        source: ic.official ? Api.base + "/apps/" + ic.appId + "/icon" : ""
        sourceSize: Qt.size(ic.size * 2, ic.size * 2)
        fillMode: Image.PreserveAspectFit; smooth: true; mipmap: true; asynchronous: true
    }
    Rectangle {   // not fetched yet (first boot offline): a plain labelled tile, never a redrawn logo
        visible: ic.official && official.status !== Image.Ready
        anchors.fill: parent; radius: ic.size * 0.22; color: Theme.raised; border.color: Theme.divider
        CText { anchors.centerIn: parent; width: parent.width - 10; text: ic.label; role: "small"; secondary: true
                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; maximumLineCount: 2 }
    }

    // ---------------- CLOAK app icon ----------------
    Item {
        id: own
        visible: !ic.official
        anchors.fill: parent

        Rectangle {   // brutal: hard offset shadow
            visible: ic.style === "brutal"
            x: ic.size * 0.06; y: ic.size * 0.06; width: parent.width; height: parent.height; radius: ic.radius; color: Theme.textPrimary
        }
        Repeater {    // neon glow / soft drop shadow, drawn as rings: no GPU effects needed
            model: ic.style === "neon" ? 5 : (ic.style === "flat" || ic.style === "soft" || ic.style === "bubbly") ? 3 : 0
            Rectangle {
                readonly property real g: (index + 1) * (ic.style === "neon" ? ic.size * 0.035 : ic.size * 0.025)
                x: -g; width: ic.width + g * 2; height: ic.height + g * 2; y: -g + (ic.style === "neon" ? 0 : ic.size * 0.05)
                radius: ic.radius + g; color: "transparent"
                border.width: g > 0 ? ic.size * 0.035 : 0
                border.color: ic.style === "neon" ? Qt.rgba(ic.hue.r, ic.hue.g, ic.hue.b, 0.22 - index * 0.04) : Qt.rgba(0, 0, 0, 0.12 - index * 0.035)
            }
        }
        Image {       // glass: a coloured glow behind frosted glass
            visible: ic.style === "glass"
            anchors.centerIn: parent; width: parent.width * 1.3; height: width
            source: "data:image/svg+xml;utf8," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><defs><radialGradient id="g"><stop offset="0" stop-color="' + ic.pair[0] + '" stop-opacity=".8"/><stop offset="1" stop-color="' + ic.pair[1] + '" stop-opacity="0"/></radialGradient></defs><circle cx="5" cy="5" r="5" fill="url(#g)"/></svg>')
        }
        Rectangle {
            id: tile
            anchors.fill: parent
            radius: ic.radius
            gradient: Gradient {
                GradientStop { position: 0; color: ic.mono ? (ic.style === "neon" ? "#0A0B10" : Theme.card)
                                                  : ic.style === "glass" ? Qt.rgba(1, 1, 1, 0.22)
                                                  : ic.style === "bubbly" || ic.style === "soft" ? ic.lighten(Qt.color(ic.pair[0]), ic.style === "bubbly" ? 0.25 : 0.1)
                                                  : ic.pair[0] }
                GradientStop { position: 1; color: ic.mono ? (ic.style === "neon" ? "#05060A" : Theme.card)
                                                  : ic.style === "glass" ? Qt.rgba(1, 1, 1, 0.08)
                                                  : ic.style === "bubbly" ? ic.lighten(Qt.color(ic.pair[1]), 0.15)
                                                  : ic.pair[1] }
            }
            border.width: ic.style === "brutal" ? Math.max(3, ic.size * 0.035) : ic.style === "neon" || ic.style === "outline" ? 1.5
                        : ic.style === "luxe" || ic.style === "terminal" || ic.style === "glass" ? 1 : 0
            border.color: ic.style === "brutal" ? Theme.textPrimary : ic.style === "neon" || ic.style === "outline" ? ic.hue
                        : ic.style === "glass" ? Qt.rgba(1, 1, 1, 0.4) : Theme.accent
            Rectangle {   // a soft top highlight gives coloured tiles some depth
                visible: !ic.mono && ic.style !== "brutal"
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 1 }
                height: parent.height * 0.5; radius: ic.radius
                gradient: Gradient { GradientStop { position: 0; color: Qt.rgba(1, 1, 1, ic.style === "glass" ? 0.3 : 0.2) }
                                     GradientStop { position: 1; color: Qt.rgba(1, 1, 1, 0) } }
            }
            Repeater {    // HUD corner marks for terminal and luxe
                model: ic.style === "terminal" || ic.style === "luxe" ? 4 : 0
                Item { width: ic.size * 0.16; height: width
                    x: index % 2 ? tile.width - width - 4 : 4; y: index < 2 ? 4 : tile.height - height - 4
                    Rectangle { width: parent.width; height: 1.5; color: Theme.accent; y: index < 2 ? 0 : parent.height - 1.5 }
                    Rectangle { height: parent.height; width: 1.5; color: Theme.accent; x: index % 2 ? parent.width - 1.5 : 0 } }
            }
        }

        // The glyph, recoloured for the style (a data URL, so no shader is needed)
        Image {
            readonly property string name: ic.glyphs[ic.appId] || (ic.appId === "cloak.weather" ? "w-" + (wx.icon || "partly") : "")
            visible: name !== ""
            source: G.url(name, String(ic.glyphColor))
            sourceSize: Qt.size(ic.size * 2, ic.size * 2)
            width: ic.size * (ic.appId === "cloak.weather" ? 0.5 : 0.58); height: width
            anchors.centerIn: parent
            anchors.verticalCenterOffset: ic.appId === "cloak.weather" ? -ic.size * 0.08 : 0
        }

        // Live: Weather shows the temperature under the current conditions
        QtObject { id: wx; property string icon: ""; property string temp: "" }
        Timer { running: ic.appId === "cloak.weather" && !ic.official && Api.token !== ""; interval: 15 * 60 * 1000
                repeat: true; triggeredOnStart: true
                onTriggered: Api.get("/weather", function(ok, d) { if (ok) { wx.icon = d.current.icon; wx.temp = Math.round(d.current.temperature) + "°" } }) }
        CText { visible: ic.appId === "cloak.weather"; text: wx.temp; anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom; anchors.bottomMargin: ic.size * 0.07; font.pixelSize: ic.size * 0.17; font.weight: Font.DemiBold
                color: ic.glyphColor }

        // Live: Calendar shows today
        Column {
            visible: ic.appId === "cloak.calendar"
            anchors.centerIn: parent; spacing: -ic.size * 0.04
            CText { anchors.horizontalCenter: parent.horizontalCenter; text: Qt.formatDate(clock.now, "ddd").toUpperCase()
                    font.pixelSize: ic.size * 0.15; font.weight: Font.Bold; font.letterSpacing: 1
                    color: ic.mono || ic.style === "brutal" ? ic.glyphColor : Qt.rgba(1, 1, 1, 0.85) }
            CText { anchors.horizontalCenter: parent.horizontalCenter; text: Qt.formatDate(clock.now, "d")
                    font.pixelSize: ic.size * 0.46; font.weight: Font.Light; color: ic.glyphColor }
        }

        // Live: Clock shows the time
        Item {
            id: face
            visible: ic.appId === "cloak.timers"
            anchors.centerIn: parent; width: ic.size * 0.7; height: width
            Rectangle { anchors.fill: parent; radius: width / 2; color: "transparent"; border.width: 1.5
                        border.color: Qt.rgba(ic.glyphColor.r, ic.glyphColor.g, ic.glyphColor.b, 0.35) }
            Repeater { model: 12
                Rectangle { id: tick; width: index % 3 ? 1.5 : 2.5; height: index % 3 ? face.width * 0.06 : face.width * 0.1; color: ic.glyphColor
                            opacity: index % 3 ? 0.5 : 1; x: face.width / 2 - width / 2; y: 3; antialiasing: true
                            transform: Rotation { origin.x: tick.width / 2; origin.y: face.height / 2 - 3; angle: index * 30 } } }
            Rectangle { id: hr; width: 3; height: face.height * 0.26; radius: 1.5; color: ic.glyphColor; antialiasing: true
                        x: face.width / 2 - width / 2; y: face.height / 2 - height
                        transform: Rotation { origin.x: hr.width / 2; origin.y: hr.height
                                              angle: (clock.now.getHours() % 12) * 30 + clock.now.getMinutes() / 2 } }
            Rectangle { id: mn; width: 2; height: face.height * 0.38; radius: 1; color: ic.glyphColor; antialiasing: true
                        x: face.width / 2 - width / 2; y: face.height / 2 - height
                        transform: Rotation { origin.x: mn.width / 2; origin.y: mn.height; angle: clock.now.getMinutes() * 6 } }
            Rectangle { id: sc; width: 1.2; height: face.height * 0.42; color: ic.mono ? Theme.accent : "#FF8A3D"; antialiasing: true
                        x: face.width / 2 - width / 2; y: face.height / 2 - height
                        transform: Rotation { origin.x: sc.width / 2; origin.y: sc.height; angle: clock.now.getSeconds() * 6 } }
            Rectangle { width: 6; height: 6; radius: 3; color: ic.glyphColor; anchors.centerIn: parent }
        }
        QtObject { id: clock; property date now: new Date() }
        Timer { running: !ic.official && (ic.appId === "cloak.timers" || ic.appId === "cloak.calendar") && ic.visible
                interval: ic.appId === "cloak.timers" ? 1000 : 60000; repeat: true; onTriggered: clock.now = new Date() }
    }
}
