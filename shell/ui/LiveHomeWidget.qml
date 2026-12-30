import QtQuick
import "../design"
import "../client"

// The house right now: a live little floor plan, who is where, and Home, Night or Away.
WidgetFrame {
    id: w
    readonly property var d: House.now
    readonly property var need: d ? d.attention.filter(function(a) { return a.level !== "info" }) : []
    readonly property int moving: d ? d.people.filter(function(p) { return !p.quiet }).length : 0
    readonly property bool roomy: height > 190
    signal openApp(string id)
    title: "Live Home"
    note: !d ? "" : !d.connected ? "" : moving === 0 ? "Nobody moving" : moving === 1 ? "1 person moving" : moving + " people moving"
    Component.onCompleted: House.watchers += 1
    Component.onDestruction: House.watchers -= 1
    Column {
        id: facts
        width: map.visible && w.width > 480 ? parent.width * 0.4 : map.visible && !w.roomy ? parent.width * 0.5 : parent.width; spacing: Theme.s1
        y: map.visible && w.height > 300 && w.width <= 480 ? map.height + Theme.s2 : 0
        Row { spacing: Theme.s2; width: parent.width
            Rectangle { width: 10; height: 10; radius: 5; anchors.verticalCenter: parent.verticalCenter; color: w.need.length ? (w.need[0].level === "danger" ? Theme.critical : Theme.warning) : Theme.good }
            CText { width: parent.width - 20; font.weight: Font.Medium; text: w.need.length === 0 ? "All good" : w.need.length === 1 ? w.need[0].text : w.need.length + " things to check" } }
        CText { width: parent.width; secondary: true; font.pixelSize: Theme.sizeSmall + 1; text: { var n = HomeStore.lit().length; return n ? n + (n === 1 ? " light on" : " lights on") : "All lights off" } }
        Item { width: 1; height: 2; visible: w.height > 170 }
        SegBar { visible: Api.can("home:locks") && (w.roomy || !map.visible) && w.d; size: 38; value: w.d ? w.d.mode : ""; model: w.width > 300 ? [["home", "Home"], ["night", "Night"], ["away", "Away"]] : [["home", "", "home"], ["night", "", "moon"], ["away", "", "lock"]]
                 onChosen: (v) => House.setMode(v) }
    }
    Canvas {
        id: map
        visible: !!House.plan && (w.width > 480 || w.height > 300 || w.height < 170)
        anchors.right: parent.right
        width: w.width > 480 ? parent.width * 0.56 : w.height < 170 ? parent.width * 0.46 : parent.width
        height: w.height > 300 && w.width <= 480 ? parent.height - facts.height - Theme.s2 : parent.height
        property var litRooms: { var o = {}; HomeStore.lit().forEach(function(l) { if (l.room) o[l.room.toLowerCase()] = String(HomeStore.lampColor(l)) }); return o }
        onLitRoomsChanged: requestPaint()
        Connections { target: House; function onNowChanged() { map.requestPaint() } function onPlanChanged() { map.requestPaint() } }
        onWidthChanged: requestPaint(); onHeightChanged: requestPaint()
        onPaint: {
            var c = getContext("2d"), P = House.plan; c.reset(); if (!P) return
            var many = P.floors.length, wide = width > height * 1.25 || many < 2, n = many, gap = 10
            P.floors.forEach(function(f, i) {
                var xs = f.outline.map(function(q) { return q[0] }), ys = f.outline.map(function(q) { return q[1] })
                var x0 = Math.min.apply(null, xs), x1 = Math.max.apply(null, xs), y0 = Math.min.apply(null, ys), y1 = Math.max.apply(null, ys)
                var bw = wide ? (width - gap * (n - 1)) / n : width, bh = wide ? height : (height - gap * (n - 1)) / n
                var k = Math.min((bw - 6) / (x1 - x0), (bh - 6) / (y1 - y0)), slot = wide ? i : n - 1 - i
                var ox = (wide ? slot * (bw + gap) : 0) + (bw - (x1 - x0) * k) / 2, oy = (wide ? 0 : slot * (bh + gap)) + (bh - (y1 - y0) * k) / 2
                function X(x) { return ox + (x - x0) * k } function Y(y) { return oy + (y1 - y) * k }
                function path(q) { c.beginPath(); q.forEach(function(p, j) { j ? c.lineTo(X(p[0]), Y(p[1])) : c.moveTo(X(p[0]), Y(p[1])) }); c.closePath() }
                c.fillStyle = Theme.fade(Theme.textPrimary, 0.05); path(f.outline); c.fill()
                f.rooms.forEach(function(r) { var lit = map.litRooms[r.name.toLowerCase()]; if (!lit) return; c.fillStyle = Theme.fade(lit, 0.42); r.parts.forEach(function(q) { path(q); c.fill() }) })
                c.strokeStyle = Theme.fade(Theme.textPrimary, 0.6); c.lineWidth = Math.max(1.2, k * 0.42); c.lineCap = "round"
                f.walls.forEach(function(q) { c.beginPath(); c.moveTo(X(q[0]), Y(q[1])); c.lineTo(X(q[2]), Y(q[3])); c.stroke() })
                if (w.d) w.d.people.forEach(function(p) { if (p.floor !== f.id) return; c.fillStyle = Theme.fade(Theme.hue(0), p.quiet ? 0.25 : 0.3); c.beginPath(); c.arc(X(p.x), Y(p.y), 9, 0, 7); c.fill()
                    c.fillStyle = p.quiet ? Theme.textMuted : Theme.hue(0); c.beginPath(); c.arc(X(p.x), Y(p.y), 4.5, 0, 7); c.fill() })
            })
        }
    }
}
