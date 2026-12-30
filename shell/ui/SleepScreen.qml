import QtQuick
import "../design"
import "../client"

// The resting screen: black or a wallpaper, with a clock that moves a little every minute so
// nothing burns in. CLOAK itself keeps running. A tap, a click, or any key wakes it, and that first
// touch does nothing else, so it can't press a button by accident.
FocusScope {
    id: s
    objectName: "sleep"
    property bool asleep: false
    property int minutes: 0          // 0: never by itself
    property bool allowed: true      // false while an app window is on top of CLOAK
    property var before: null
    visible: asleep
    z: 900

    // restart() and stop() rather than a binding on running: restart() would undo the binding
    readonly property bool counting: minutes > 0 && allowed && !asleep
    onCountingChanged: activity()
    onMinutesChanged: activity()
    function activity() { if (counting) idle.restart(); else idle.stop() }
    function sleep() {
        if (asleep) return
        Qt.inputMethod.hide()
        before = Window.activeFocusItem
        now = new Date(); move()
        asleep = true
        opened.restart()
        forceActiveFocus()
    }
    function wake() {
        if (!asleep) return
        asleep = false
        if (before) before.forceActiveFocus()
        before = null
    }
    property date now: new Date()
    readonly property bool logo: wall.indexOf("cloak-os") === 0
    onWallChanged: if (asleep) move()
    function move() {
        // Beside the logo, not over it
        var side = logo ? Math.max(0, width * 0.34 - face.width - Theme.s6) : Math.max(0, width - face.width - Theme.s6 * 2)
        face.x = Theme.s6 + Math.random() * side
        if (logo && Math.random() > 0.5) face.x = width - face.width - face.x
        face.y = Theme.s6 + Math.random() * Math.max(0, height - face.height - Theme.s6 * 2)
    }

    Timer { id: idle; interval: Math.max(1, s.minutes) * 60000; onTriggered: if (s.counting) s.sleep() }
    Timer { interval: 1000; running: s.asleep; repeat: true
            onTriggered: { var n = new Date(); if (n.getMinutes() !== s.now.getMinutes()) { s.now = n; s.move() } } }
    // The tap that chose "Sleep now" is still lifting: don't let it wake the screen again
    Timer { id: opened; interval: 500 }

    Rectangle { anchors.fill: parent; color: "black" }
    readonly property string wall: { var v = Api.settings["appearance.sleep_wallpaper"] || "black"; return v === "same" ? (Theme.wallpaperNight !== "" && Sky.night ? Theme.wallpaperNight : Theme.wallpaper) : v === "black" ? "none" : v }
    onAsleepChanged: Api.resting = asleep
    // A picture stays only while the screen rests with one: it is loaded when needed and let go after
    Loader { anchors.fill: parent; active: s.asleep && s.wall !== "none"
             sourceComponent: Wallpaper { wall: s.wall; blank: "black"; running: s.asleep; dim: (Api.settings["appearance.sleep_dim"] !== undefined ? Api.settings["appearance.sleep_dim"] : 45) / 100 } }
    Column {
        id: face
        spacing: Theme.s2
        opacity: s.wall === "none" ? 0.45 : 0.86
        CText { anchors.horizontalCenter: parent.horizontalCenter; color: "white"; font.pixelSize: s.logo ? 58 : 96; font.weight: Font.Light; text: Api.fmtTime(s.now) }
        CText { anchors.horizontalCenter: parent.horizontalCenter; color: "white"; text: Qt.formatDate(s.now, "dddd, MMMM d") }
        CText { objectName: "wakeHint"; anchors.horizontalCenter: parent.horizontalCenter; color: "white"; role: "small"; topPadding: Theme.s3
                text: Input.lastPointer === "mouse" ? "Click or press any key to wake" : "Tap the screen to wake" }
    }
    MouseArea {
        anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.AllButtons
        cursorShape: Qt.BlankCursor
        onClicked: if (!opened.running) s.wake()
        onWheel: (w) => { w.accepted = true; if (!opened.running) s.wake() }
    }
    Keys.onShortcutOverride: (e) => { e.accepted = true }     // Tab, Escape and the like wake it too
    Keys.onPressed: (e) => { e.accepted = true; if (!opened.running) s.wake() }
    Keys.onReleased: (e) => { e.accepted = true }
}
