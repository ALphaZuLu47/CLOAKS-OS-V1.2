import QtQuick
import "../design"
import "../client"

// Small: a time card. Wide: the time, a greeting and what matters next.
WidgetFrame {
    id: w
    property date now: new Date()
    readonly property bool wide: width > 620
    property var events: []
    Timer { interval: 1000; running: w.visible; repeat: true; onTriggered: w.now = new Date() }
    function load() { Api.get("/events", function(ok, d) { if (ok) w.events = d }) }
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.event") === 0) w.load() } }
    readonly property var next: events.filter(function(e) { return !e.all_day && new Date(e.ends_at) > w.now })[0] || null
    function greeting() {
        var h = now.getHours(), part = h < 5 ? "Good night" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"
        return Api.me ? part + ", " + Api.me.name : part
    }
    readonly property bool face: look === "analog"
    Item { visible: w.face; id: dial; height: parent.height; width: height; readonly property bool alone: w.width < w.height * 1.7 || w.wide; x: alone && !w.wide ? (parent.width - width) / 2 : 0
        Rectangle { anchors.fill: parent; radius: width / 2; color: Theme.tile }
        Repeater { model: 12
            Item { anchors.fill: parent; rotation: index * 30
                Rectangle { anchors.horizontalCenter: parent.horizontalCenter; y: parent.height * 0.05; width: index % 3 ? 2 : 4; height: parent.height * (index % 3 ? 0.05 : 0.08); radius: 1; color: index % 3 ? Theme.textMuted : Theme.textPrimary } } }
        component Hand: Item { property real turn; property real reach; property real thick; property color c: Theme.textPrimary; anchors.fill: parent; rotation: turn
            Rectangle { anchors.horizontalCenter: parent.horizontalCenter; width: parent.thick; radius: width / 2; color: parent.c; height: parent.height * parent.reach; y: parent.height / 2 - height + width } }
        Hand { turn: (w.now.getHours() % 12 + w.now.getMinutes() / 60) * 30; reach: 0.27; thick: Math.max(5, dial.width * 0.035) }
        Hand { turn: (w.now.getMinutes() + w.now.getSeconds() / 60) * 6; reach: 0.39; thick: Math.max(4, dial.width * 0.025) }
        Hand { turn: w.now.getSeconds() * 6; reach: 0.42; thick: 2; c: Theme.restrained ? Theme.accent : Theme.hue(3) }
        Rectangle { anchors.centerIn: parent; width: Math.max(8, dial.width * 0.06); height: width; radius: width / 2; color: Theme.restrained ? Theme.accent : Theme.hue(3) } }
    Column { visible: w.face && !dial.alone; x: dial.width + Theme.s4; width: parent.width - x; anchors.verticalCenter: parent.verticalCenter
        CText { text: Qt.formatDate(w.now, "dddd"); role: "heading"; width: parent.width }
        CText { text: Qt.formatDate(w.now, "MMMM d"); secondary: true; width: parent.width } }
    Column {
        visible: !w.face
        anchors.verticalCenter: parent.verticalCenter
        width: w.wide ? undefined : parent.width
        spacing: -4
        Row { spacing: 6
            CText { id: big; role: "display"; font.pixelSize: Math.round((w.wide ? 92 : Math.min(72, w.width * 0.2)) * Theme.fontScale); lineHeight: 0.9
                    text: Api.clock24() ? Qt.formatTime(w.now, "HH:mm") : Qt.formatTime(w.now, "h:mm AP").split(" ")[0] }
            CText { visible: !Api.clock24(); text: Qt.formatTime(w.now, "AP"); role: "heading"; secondary: true; anchors.baseline: big.baseline } }
        CText { visible: !w.wide; text: Qt.formatDate(w.now, "dddd, MMMM d"); role: "body"; secondary: true; width: parent.width }
    }
    Column {
        visible: w.wide
        anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
        width: parent.width * 0.52; spacing: Theme.s3
        Column { width: parent.width
            CText { width: parent.width; role: "title"; font.weight: Font.Normal; text: Qt.formatDate(w.now, "dddd, MMMM d") }
            CText { width: parent.width; text: w.greeting(); secondary: true } }
        Flow { width: parent.width; spacing: Theme.s2; height: 38; clip: true
            Repeater { model: [w.next ? ["calendar", (new Date(w.next.starts_at) > w.now ? Api.fmtTime(w.next.starts_at) + " " : "Now: ") + w.next.title, "cloak.calendar"] : null,
                               Sky.now ? ["w-" + Sky.now.current.icon, Math.round(Sky.now.current.temperature) + "°, high " + Math.round(Sky.now.daily[0].high) + "°", "cloak.weather"] : null,
                               HomeStore.kind("light").length ? ["bulb", HomeStore.lit().length ? HomeStore.lit().length + (HomeStore.lit().length === 1 ? " light on" : " lights on") : "Lights off", "cloak.home"] : null].filter(function(x) { return x })
                Rectangle { height: 38; width: Math.min(260, chip.implicitWidth + Theme.s4 * 2); radius: Theme.buttonShape === "square" ? Theme.radiusControl : 19; color: Theme.tile
                    Row { id: chip; anchors.centerIn: parent; spacing: Theme.s2; Icon { name: modelData[0]; size: 18; anchors.verticalCenter: parent.verticalCenter }
                          CText { text: modelData[1]; font.pixelSize: Theme.sizeSmall + 1; width: Math.min(implicitWidth, 200); anchors.verticalCenter: parent.verticalCenter } } } } }
    }
}
