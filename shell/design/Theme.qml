pragma Singleton
import QtQuick

// CLOAK design tokens. Defaults are the "Cloak" theme; apply() switches to any of
// the presets in services/cloak/data/themes.json (served at /api/v1/system/looks)
// with the household's accent, font, card style and wallpaper choices on top.
QtObject {
    id: t
    // Surfaces
    property color background: "#0B0B0C"
    property color card: "#151517"
    property color raised: "#1E1E21"
    property color pressed: "#26262A"
    property color divider: "#2A2A2E"

    // Text
    property color textPrimary: "#EDEDEF"
    property color textSecondary: "#A1A1A6"
    property color textMuted: "#6B6B70"

    // The one accent and what sits on it
    property color accent: "#C9CACE"
    property color textOnAccent: "#0B0B0C"
    property color focusRing: textPrimary

    // Status
    readonly property color good: "#6FBF8E"
    readonly property color warning: "#D9B45A"
    readonly property color critical: "#E0705F"

    // Look. Each theme names a style (services/cloak/data/themes.json "styles") that sets
    // the widgets' shape language; the household only changes the accent.
    property string mode: "dark"            // "dark" | "light": picks the icon tone
    property string cardStyle: "flat"       // flat | outline | soft | glass | neon | luxe | brutal | bubbly | terminal
    property int borderWidth: 0
    property color borderColor: divider
    property real glow: 0                   // accent glow strength around cards (neon)
    property bool hardShadow: false         // offset solid shadow (brutalist)
    property bool softShadow: false
    property bool corners: false            // HUD corner marks (neon)
    property bool styleCaps: true
    // Widget titles in spaced capitals, or plain title case (the newer look keeps capitals for the technical styles)
    readonly property bool headerCaps: styleCaps && (!vivid || ["neon", "terminal", "brutal"].indexOf(cardStyle) >= 0)
    property bool headerRule: false         // a line under widget titles (luxe, terminal)
    property string buttonShape: "rounded"  // pill | rounded | square
    property int clockWeight: Font.Light
    property real fontScale: 1.0
    property bool translucent: false
    property var loadedFonts: ({})          // font id -> family name of a bundled font (see Main.qml)
    property string wallpaper: "none"       // none | preset id | photo:<id>
    property var wallpaperStops: []
    property string wallpaperNight: ""      // another one after sunset, or ""
    property real wallpaperDim: 0.25
    property int columns: 3
    readonly property bool walled: wallpaper !== "none"
    // ---- the newer, richer look (Settings › Appearance › Style). "original" keeps the first one.
    property bool vivid: true
    property bool sideBar: false            // apps down the left side instead of along the bottom
    // Themes with a strict palette (gold on black, one-colour terminals) stay inside it
    readonly property bool restrained: ["luxe", "terminal", "neon", "outline"].indexOf(cardStyle) >= 0
    readonly property color lamp: restrained ? accent : "#FFC774"
    property var themeHues: []              // a theme may bring its own six colours
    readonly property var hues: themeHues.length ? themeHues
        : restrained ? [accent, mix(accent, textPrimary, 0.45), mix(accent, background, 0.35), mix(accent, textSecondary, 0.5), mix(accent, textPrimary, 0.7), mix(accent, background, 0.2)]
        : mode === "light" ? ["#3F6FE0", "#8A4FD8", "#3E9A4B", "#D8503F", "#C78310", "#178F8A"]
        : ["#7EA6FF", "#B98BFF", "#9BDC6A", "#FF8574", "#FFC55C", "#5FD6CB"]
    function hue(i) { return hues[((i % hues.length) + hues.length) % hues.length] }
    // The same words always get the same colour (events, notes, lists)
    function hueFor(text) { var h = 7; for (var i = 0; i < (text || "").length; i++) h = (h * 131 + text.charCodeAt(i)) % 1000003; return hue(h ^ (h >> 5)) }
    function mix(a, b, t) { a = Qt.color(a); b = Qt.color(b); return Qt.rgba(a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t, a.b + (b.b - a.b) * t, a.a + (b.a - a.a) * t) }
    function fade(c, a) { c = Qt.color(c); return Qt.rgba(c.r, c.g, c.b, a) }
    function inkOn(c) { return luminance(Qt.color(c)) > 0.3 ? "#0C0C0E" : "#FFFFFF" }
    // A tile inside a card: a step lighter than the card, see-through over a wallpaper
    readonly property color tile: { var c = mode === "dark" ? mix(raised, textPrimary, 0.05) : raised; return translucent ? Qt.rgba(c.r, c.g, c.b, 0.55) : c }
    readonly property color well: mode === "dark" ? mix(raised, "#000000", 0.42) : mix(raised, "#000000", 0.09)      // a groove: empty slider, unlit ring
    readonly property int radiusTile: Math.max(Math.min(radiusCard, 4), Math.round(radiusCard * 0.72))
    // Cards are slightly see-through over a wallpaper, more so in the glass style.
    readonly property color cardColor: translucent ? Qt.rgba(card.r, card.g, card.b, walled ? 0.55 : 0.8)
                                     : walled ? Qt.rgba(card.r, card.g, card.b, 0.88) : card

    // Type: sizes are pixels at 1280x800 on a 10-inch panel
    property string fontFamily: "Inter"
    readonly property int sizeDisplay: Math.round(96 * fontScale)
    readonly property int sizeHero: Math.round(48 * fontScale)
    readonly property int sizeTitle: Math.round(28 * fontScale)
    readonly property int sizeHeading: Math.round(20 * fontScale)
    readonly property int sizeBody: Math.round(16 * fontScale)
    readonly property int sizeSmall: Math.max(12, Math.round(13 * fontScale))

    // Spacing (4-point grid), shape and touch
    readonly property int s1: 4
    readonly property int s2: 8
    readonly property int s3: 12
    readonly property int s4: 16
    readonly property int s5: 24
    readonly property int s6: 32
    readonly property int s7: 48
    property int radiusCard: 20
    readonly property int radiusControl: buttonShape === "pill" ? 24 : buttonShape === "square" ? Math.min(radiusCard, 4) : Math.max(4, Math.round(radiusCard * 0.6))
    readonly property int touchTarget: 48

    // Motion: confirms actions, never decorates. reduceMotion comes from Settings.
    property bool reduceMotion: false
    readonly property int quick: reduceMotion ? 0 : 150
    readonly property int panel: reduceMotion ? 0 : 250

    function luminance(c) {
        function ch(v) { return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4) }
        return 0.2126 * ch(c.r) + 0.7152 * ch(c.g) + 0.0722 * ch(c.b)
    }
    // onAccent: an icon drawn on an accent-coloured button.
    // `on`: the colour it is drawn on, when that isn't the page or a card.
    function icon(name, onAccent, on) {
        var darkInk = on ? inkOn(on) !== "#FFFFFF" : onAccent ? luminance(accent) > 0.45 : mode === "light"
        return Qt.resolvedUrl("../icons/" + (darkInk ? "dark" : "light") + "/" + name + ".svg")
    }

    function apply(looks, s) {
        if (!looks || !looks.themes) return
        var th = looks.themes.filter(function(x) { return x.id === s["appearance.theme"] })[0] || looks.themes[0]
        background = th.bg; card = th.card; raised = th.raised; pressed = th.pressed; divider = th.divider
        textPrimary = th.ink; textSecondary = th.ink2; textMuted = th.mute
        mode = th.mode; radiusCard = th.radius; themeHues = th.hues || []
        vivid = s["appearance.interface"] !== "original"; sideBar = vivid && s["dashboard.nav"] === "side"
        accent = s["appearance.accent"] || th.accent
        textOnAccent = luminance(accent) > 0.45 ? "#0B0B0C" : "#FFFFFF"
        var f = looks.fonts.filter(function(x) { return x.id === th.font })[0]
        fontFamily = f ? (loadedFonts[f.id] || f.family) : "Inter"
        fontScale = (f && f.scale ? f.scale : 1.0) * (s["display.text_size"] || 1.0)   // the theme font, times Settings › Display › Text size
        var st = looks.styles.filter(function(x) { return x.id === th.style })[0] || looks.styles[0]
        cardStyle = st.id
        borderWidth = st.border
        borderColor = st.tone === "accent" ? Qt.rgba(accent.r, accent.g, accent.b, st.border > 1 ? 1 : 0.45)
                    : st.tone === "faint" ? Qt.rgba(textPrimary.r, textPrimary.g, textPrimary.b, 0.13) : st.tone === "ink" ? (st.translucent ? Qt.rgba(textPrimary.r, textPrimary.g, textPrimary.b, 0.14) : textPrimary) : divider
        glow = st.glow || 0
        hardShadow = st.shadow === "hard"; softShadow = st.shadow === "soft"
        corners = st.corners === true; styleCaps = st.header === "caps"; headerRule = st.rule === true
        buttonShape = st.button; translucent = st.translucent === true
        clockWeight = st.clock <= 200 ? Font.ExtraLight : st.clock <= 300 ? Font.Light : st.clock <= 400 ? Font.Normal
                    : st.clock <= 500 ? Font.Medium : Font.Bold
        wallpaper = s["appearance.wallpaper"] || "none"; wallpaperNight = s["appearance.wallpaper_night"] || ""
        var w = looks.wallpapers.filter(function(x) { return x.id === wallpaper })[0]
        wallpaperStops = w && w.stops ? w.stops : []
        wallpaperDim = (s["appearance.wallpaper_dim"] !== undefined ? s["appearance.wallpaper_dim"] : 25) / 100
        columns = s["dashboard.columns"] || 3
        reduceMotion = s["appearance.reduce_motion"] === true
    }
}
