import QtQuick
import "../design"
import "../client"

// "Hey Alex": the few things that matter in the next hours, worked out from your own calendar, tasks and home.
WidgetFrame {
    id: w
    property var events: []
    property var tasks: []
    property date now: new Date()
    signal openApp(string id)
    function load() { Api.get("/events", function(ok, d) { if (ok) w.events = d }); Api.get("/tasks?include_done=false", function(ok, d) { if (ok) w.tasks = d }) }
    Component.onCompleted: load()
    Timer { interval: 60000; running: true; repeat: true; onTriggered: w.now = new Date() }
    Connections { target: Api; function onEvent(topic) { if (topic.indexOf("pim.") === 0) w.load() } }
    readonly property var ideas: {
        var o = [], t = Api.isoLocal(now).slice(0, 10), h = now.getHours()
        HomeStore.devices.filter(function(d) { return HomeStore.alarm(d) }).forEach(function(d) { o.push({ t: d.name, s: d.state.leak ? "Found water. Check it now" : "Found smoke. Check it now", i: "drop", c: Theme.critical, go: "cloak.live" }) })
        var next = events.filter(function(e) { return !e.all_day && new Date(e.ends_at) > w.now })[0]
        if (next) { var m = Math.round((new Date(next.starts_at) - w.now) / 60000); o.push({ t: next.title, s: m <= 0 ? "Happening now" : m < 60 ? "In " + m + " minutes" : "At " + Api.fmtTime(next.starts_at), i: "calendar", c: Theme.hueFor(next.title), go: "cloak.calendar" }) }
        var open = HomeStore.devices.filter(function(d) { return d.available && d.state.lock === "unlocked" })
        if (open.length) o.push({ t: open[0].name + " is unlocked", s: "Tap to lock it", i: "unlock", c: Theme.warning, act: function() { HomeStore.set(open[0].id, { lock: "locked" }) } })
        if (h >= 21 || h < 5) { var n = HomeStore.lit().length; if (n) o.push({ t: n + (n === 1 ? " light still on" : " lights still on"), s: "Tap to turn off", i: "bulb", c: Theme.lamp, act: function() { HomeStore.allLights(false) } }) }
        var due = tasks.filter(function(k) { return k.due_date && k.due_date <= t })
        if (due.length) o.push({ t: due[0].title, s: due.length > 1 ? "And " + (due.length - 1) + " more due" : due[0].due_date < t ? "Overdue" : "Due today", i: "tasks", c: Theme.hue(2), go: "cloak.tasks" })
        var wx = Sky.now, wet = wx ? wx.hourly.filter(function(x) { return x.precip_chance >= 50 })[0] : null
        if (wet) o.push({ t: "Rain likely", s: "From about " + Api.fmtTime(wet.time), i: "w-rain", c: Theme.hue(0), go: "cloak.weather" })
        else if (wx && wx.daily.length > 1 && h >= 18) o.push({ t: "Tomorrow, " + Math.round(wx.daily[1].high) + "°", s: "Low of " + Math.round(wx.daily[1].low) + "°", i: "w-" + wx.daily[1].icon, c: Theme.hue(0), go: "cloak.weather" })
        return o
    }
    readonly property real inner: height - padding * 2
    readonly property int fit: Math.max(1, Math.floor((height - head.height - 60) / 82))
    Column { id: head; width: parent.width; spacing: -4; topPadding: w.height > 300 ? Theme.s3 : 0
        CText { text: (Api.me ? "Hey " + Api.me.name : "Hey") + ","; role: "title"; font.weight: Font.Normal; secondary: true }
        CText { width: parent.width; wrapMode: Text.WordWrap; role: "title"; font.weight: Font.DemiBold; color: Theme.restrained || Theme.mode === "light" ? Theme.textPrimary : Theme.mix(Theme.hue(0), "#FFFFFF", 0.25)
                text: w.ideas.length ? (Math.min(w.ideas.length, w.fit) <= 1 ? "one thing for you" : Math.min(w.ideas.length, w.fit) + " things for you") : "nothing to worry about" } }
    Column { id: cards; anchors.top: head.bottom; anchors.topMargin: tight ? Theme.s2 : Theme.s4; width: parent.width; spacing: Theme.s2
        // a small widget has room for one slim line instead of a card cut in half
        readonly property real room: w.inner - head.height - Theme.s4
        readonly property bool tight: room < 70
        Repeater { model: w.ideas.slice(0, w.fit)
            Rectangle { width: parent.width; height: cards.tight ? 38 : 74; radius: cards.tight ? 12 : Theme.radiusTile; color: Theme.mix(Theme.raised, modelData.c, ia.pressed ? 0.45 : 0.3)
                Column { x: Theme.s4; anchors.verticalCenter: parent.verticalCenter; width: parent.width - (cards.tight ? 54 : 86); spacing: -1
                    CText { text: modelData.t + (cards.tight ? " · " + modelData.s : ""); font.weight: Font.DemiBold; width: parent.width; elide: Text.ElideRight } CText { visible: !cards.tight; text: modelData.s; font.pixelSize: Theme.sizeSmall + 1; width: parent.width; color: Theme.mix(Theme.textSecondary, Theme.textPrimary, 0.4) } }
                Rectangle { width: cards.tight ? 28 : 44; height: width; radius: Theme.buttonShape === "square" ? 4 : width / 2; color: modelData.c; anchors.right: parent.right; anchors.rightMargin: Theme.s3 + 2; anchors.verticalCenter: parent.verticalCenter
                    Icon { anchors.centerIn: parent; name: modelData.i; size: cards.tight ? 16 : 24; on: parent.color } }
                MouseArea { id: ia; anchors.fill: parent; enabled: !w.editing; cursorShape: Qt.PointingHandCursor; onClicked: modelData.act ? modelData.act() : w.openApp(modelData.go) } } } }
}
