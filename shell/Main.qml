import QtQuick
import QtQuick.Window
import QtQuick.Controls.Basic
import QtQuick.VirtualKeyboard
import "design"
import "client"
import "ui"

// CLOAK HOME shell. Runs full screen under the kiosk compositor (see os/overlay).
// Pass --windowed after "--" on the command line for development on a desktop.
Window {
    id: win
    width: 1280
    height: 800
    visible: true
    color: Theme.background
    title: "CLOAK"
    visibility: Qt.application.arguments.indexOf("--windowed") >= 0 ? Window.Windowed : Window.FullScreen

    property string view: "loading"   // loading | setup | signin | home

    function boot() {
        Api.get("/auth/status", function(ok, d) {
            if (!ok) { retry.start(); return }
            if (d.needs_setup) { win.view = "setup"; return }
            if (!Api.token) { win.view = "signin"; return }
            Api.loadMe(function(signedIn) {
                win.view = signedIn ? "home" : "signin"
                if (signedIn) Api.connectEvents()
            })
        })
    }
    Timer { id: retry; interval: 1500; onTriggered: win.boot() }
    // Development: "--open=cloak.settings" opens that screen once signed in.
    onViewChanged: if (view === "home") {
        var a = Qt.application.arguments.filter(function(x) { return x.indexOf("--open=") === 0 })
        if (a.length) shell.open(a[0].slice(7))
    }
    Component.onCompleted: boot()

    // ---- keyboard, mouse and touch ------------------------------------------
    // Which devices are plugged in (cloakd reads them; re-checked for hot-plugging)
    function readInput() {
        Api.get("/system/input", function(ok, d) { if (ok) { Input.keyboard = d.keyboard; Input.mouse = d.mouse; Input.touchscreen = d.touchscreen } })
    }
    Timer { interval: 4000; running: true; repeat: true; triggeredOnStart: true; onTriggered: win.readInput() }
    Binding { target: Input; property: "oskSetting"; value: (Api.settings && Api.settings["input.onscreen_keyboard"]) || "auto" }
    // Whatever was used last decides: moving the mouse shows the pointer and hover
    // highlights; touching the screen hides them again.
    // (Only real movement counts: a window gets one hover event when it opens, and after every
    // touch one that puts a "mouse" where the finger was.)
    property real touchedAt: 0
    property point touchedWhere: Qt.point(-1, -1)
    HoverHandler {
        property point was: Qt.point(-1, -1)
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        onPointChanged: {
            var p = point.position
            if (Date.now() - win.touchedAt < 700 || Math.abs(p.x - win.touchedWhere.x) + Math.abs(p.y - win.touchedWhere.y) < 3) { was = p; return }
            if (was.x >= 0 && Math.abs(p.x - was.x) + Math.abs(p.y - was.y) > 2) { Input.lastPointer = "mouse"; Input.mouse = true; Input.keyNav = false; rest.activity() }
            was = p
        }
    }
    PointHandler {
        acceptedDevices: PointerDevice.TouchScreen
        onActiveChanged: { rest.activity(); if (active) { Input.lastPointer = "touch"; Input.keyNav = false } }
    }
    PointHandler {
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        onActiveChanged: { rest.activity(); if (active) Input.keyNav = false }
    }
    // Tab and Shift+Tab move between buttons, rows and fields; focus rings show from then on
    Shortcut { sequences: ["Tab"]; onActivated: win.tabTo(true) }
    Shortcut { sequences: ["Backtab"]; onActivated: win.tabTo(false) }
    function tabTo(forward) {
        Input.keyNav = true
        var from = win.activeFocusItem || win.contentItem
        var next = from.nextItemInFocusChain(forward)
        if (next) next.forceActiveFocus(forward ? Qt.TabFocusReason : Qt.BacktabFocusReason)
    }
    // Shortcuts (listed in Settings › Keyboard and mouse)
    Shortcut { sequence: "Esc"; onActivated: win.goBack() }
    Shortcut { sequence: "Ctrl+Home"; onActivated: if (win.view === "home") { assistant.close(); shell.current = "" } }
    Shortcut { sequence: "Ctrl+Space"; onActivated: if (win.view === "home") assistant.open() }
    Shortcut { sequence: "Ctrl+,"; onActivated: if (win.view === "home") shell.open("cloak.settings") }
    Shortcut { sequence: "Ctrl+Shift+A"; onActivated: if (win.view === "home") shell.open("launcher") }
    function goBack() {
        if (Qt.inputMethod.visible) { Qt.inputMethod.hide(); return }
        if (assistant.opened) { assistant.close(); return }
        if (page.item && page.item.back) page.item.back()
    }

    // Re-skin whenever the household changes the look (or another screen does).
    function restyle() { Theme.apply(Api.looks, Api.settings) }
    Connections { target: Api; function onSettingsChanged() { win.restyle() } function onLooksChanged() { win.restyle() } }
    // Themes' bundled fonts (shell/fonts, SIL Open Font Licence): load each once.
    Instantiator {
        model: Api.looks ? Api.looks.fonts.filter(function(f) { return !!f.file }) : []
        delegate: QtObject {
            property FontLoader regular: FontLoader { source: Qt.resolvedUrl("fonts/" + modelData.file)
                onStatusChanged: if (status === FontLoader.Ready) { var m = Theme.loadedFonts; m[modelData.id] = name; Theme.loadedFonts = m; win.restyle() } }
            property FontLoader bold: FontLoader { source: Qt.resolvedUrl("fonts/" + modelData.bold) }
        }
    }

    Connections {
        target: Api
        function onUnauthorized() { if (win.view === "home") win.view = "signin" }
        function onTokenChanged() { if (!Api.token && win.view === "home") win.view = "signin" }
        function onEvent(topic, data) {
            if (topic === "notify.created" && data.priority === "high") { rest.wake(); toast.show(data.title) }
            // The session launcher restarts into the other mode once this shell exits.
            if (topic === "session.mode.requested" && data.mode === "desktop") Qt.quit()
            // Settings › Developer › "Restart CLOAK": the session launcher starts the shell again.
            if (topic === "session.restart") Qt.quit()
        }
    }

    // ---- loading ----------------------------------------------------------
    Column {
        visible: win.view === "loading"
        anchors.centerIn: parent
        spacing: Theme.s4
        Icon { name: "logo"; size: 72; anchors.horizontalCenter: parent.horizontalCenter }
        CText { text: "CLOAK"; role: "title"; font.letterSpacing: 10; anchors.horizontalCenter: parent.horizontalCenter }
    }

    Loader {
        width: parent.width; height: parent.height; y: -win.lift
        active: win.view === "setup"
        sourceComponent: Onboarding { onFinished: { win.view = "home"; Api.connectEvents() } }
    }
    Loader {
        anchors.fill: parent
        active: win.view === "signin"
        sourceComponent: SignIn { onSignedIn: win.view = "home" }
    }

    // ---- home + apps ------------------------------------------------------
    Item {
        id: shell
        objectName: "shell"
        width: parent.width; height: parent.height
        y: -win.lift
        Behavior on y { NumberAnimation { duration: Theme.panel; easing.type: Easing.OutCubic } }
        visible: win.view === "home"

        Loader {
            anchors.fill: parent
            active: win.view === "home"
            enabled: shell.current === ""      // taps on an open page must not reach the home screen behind it
            source: Theme.vivid ? "ui/Home.qml" : "ui/classic/Home.qml"      // Settings › Appearance › Style
            onLoaded: {
                item.openApp.connect(function(id) { shell.open(id) })
                item.openLauncher.connect(function() { shell.open("launcher") })
                item.openAssistant.connect(function() { assistant.open() })
            }
        }

        property string current: ""
        property string section: ""
        function open(id) {
            if (id === "cloak.assistant") { assistant.open(); return }
            if (id === "cloak.live") { Api.post("/live/open", {}, function(ok, d) { toast.show(ok ? "Opening Live Home…" : d.detail) }); return }
            if (id === "cloak.desktop") { switchMode("desktop", ""); return }
            if (["spotify", "apple-music", "youtube", "chrome", "home-assistant"].indexOf(id) >= 0) { openWebApp(id); return }
            if (id.indexOf("desktop:") === 0) { switchMode("desktop", id.slice(8)); return }
            var parts = id.split("/")        // "cloak.settings/updates" opens that section
            section = parts[1] || ""
            current = parts[0]
        }
        function openWebApp(id) {
            Api.post("/media/apps/" + id + "/open", {}, function(ok, d) { if (!ok) toast.show(d.detail); else toast.show("Opening…") })
        }
        function switchMode(mode, app) {
            Api.post("/system/session/mode", { mode: mode, open_app: app || null }, function(ok, d) {
                if (!ok) toast.show(d.detail)
            })
        }
        readonly property var pages: ({
            "launcher": "ui/Launcher.qml", "cloak.calendar": "ui/CalendarPage.qml", "cloak.tasks": "ui/TasksPage.qml",
            "cloak.notes": "ui/NotesPage.qml", "cloak.timers": "ui/TimersPage.qml", "cloak.weather": "ui/WeatherPage.qml",
            "cloak.settings": "ui/SettingsPage.qml", "cloak.notifications": "ui/NotificationsPage.qml",
            "cloak.media": "ui/MediaPage.qml", "cloak.home": "ui/SmartHomePage.qml", "cloak.podcasts": "ui/PodcastsPage.qml" })

        Loader {
            id: page
            anchors.fill: parent
            readonly property var redone: ["cloak.calendar", "cloak.weather", "cloak.home", "cloak.tasks", "cloak.notes", "cloak.timers", "cloak.media", "cloak.notifications"]      // these also exist in the original look
            source: !shell.current || !shell.pages[shell.current] ? "" : !Theme.vivid && redone.indexOf(shell.current) >= 0
                    ? shell.pages[shell.current].replace("ui/", "ui/classic/") : shell.pages[shell.current]
            opacity: status === Loader.Ready ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: Theme.quick } }
            onLoaded: {
                item.back.connect(function() { shell.current = "" })
                if (shell.section && item.section !== undefined) item.section = shell.section
                if (item.openApp) item.openApp.connect(function(id) { shell.open(id) })
                if (item.openDesktopApp) item.openDesktopApp.connect(function(id, name) { shell.switchMode("desktop", id) })
                if (item.sleepNow) item.sleepNow.connect(function() { rest.sleep() })
                if (item.switchToDesktop) item.switchToDesktop.connect(function() { shell.switchMode("desktop", "") })
            }
        }
        AssistantSheet { id: assistant; objectName: "assistant" }
    }

    // Resting screen (Settings › Display and Settings › Power). Not while an app such as
    // YouTube is on top: then this window isn't the active one.
    SleepScreen {
        id: rest
        anchors.fill: parent
        minutes: Api.settings && Api.settings["display.sleep_minutes"] !== undefined ? Api.settings["display.sleep_minutes"] : 0
        allowed: win.active && win.view !== "loading"
    }
    Connections { target: Qt.inputMethod; function onCursorRectangleChanged() { rest.activity() } }   // typing
    onActiveFocusItemChanged: rest.activity()

    Toast { id: toast }

    // Typing: move the page up when the keyboard would cover the field, and close the keyboard
    // with a tap anywhere outside the field and the keyboard, as phones do. The tap still does
    // what it normally does, and scrolling doesn't count.
    readonly property bool typing: Qt.inputMethod.visible && Input.onScreenKeyboard
    readonly property Item typingIn: activeFocusItem && activeFocusItem.cursorRectangle !== undefined ? activeFocusItem : null
    property real lift: 0
    function relift() {
        if (!typing || !typingIn) { lift = 0; return }
        var bottom = typingIn.mapToItem(null, 0, typingIn.height).y - shell.y      // where it is without any lift
        lift = Math.max(0, Math.min(keyboard.height, bottom + Theme.s6 - (height - keyboard.height)))
    }
    onTypingChanged: relift()
    onTypingInChanged: relift()
    // Sees every press first and lets it through. (A PointHandler on the window misses the
    // touches that a button or a field takes for itself.)
    MouseArea {
        objectName: "pressWatch"
        anchors.fill: parent; z: 999
        onPressed: (m) => {
            m.accepted = false
            if (m.source !== Qt.MouseEventNotSynthesized) {
                win.touchedAt = Date.now(); win.touchedWhere = Qt.point(m.x, m.y)
                Input.lastPointer = "touch"; Input.keyNav = false }
            rest.activity()
            if (!win.typing || !win.typingIn || m.y >= keyboard.y) return
            var f = win.typingIn, q = f.mapFromItem(null, m.x, m.y)
            if (q.x < 0 || q.y < 0 || q.x > f.width || q.y > f.height) { away.field = f; away.restart() }
        }
    }
    // A moment later, so that a button that was tapped doesn't move away under the finger
    Timer { id: away; interval: 300
            property Item field: null
            onTriggered: {
                if (!field || win.typingIn !== field) return                          // the tap went to another field
                for (var i = field.parent; i; i = i.parent) if (i.dragging === true) return      // scrolling
                field.focus = false; win.contentItem.forceActiveFocus() } }

    // On-screen keyboard for the touchscreen (Qt Virtual Keyboard). Kept out of the way
    // while a real keyboard is used (Settings › Keyboard, mouse, touch can change that).
    InputPanel {
        id: keyboard
        objectName: "osk"
        z: 200
        width: parent.width
        visible: Input.onScreenKeyboard
        y: Qt.inputMethod.visible && Input.onScreenKeyboard ? parent.height - height : parent.height
        Behavior on y { NumberAnimation { duration: Theme.panel; easing.type: Easing.OutCubic } }
    }

    // No mouse in use: hide the pointer, as tablets do. It comes back the moment the mouse moves.
    MouseArea {
        objectName: "touchCursor"
        anchors.fill: parent
        z: 1000
        visible: !Input.pointerMode
        acceptedButtons: Qt.NoButton
        cursorShape: Qt.BlankCursor
    }
}
