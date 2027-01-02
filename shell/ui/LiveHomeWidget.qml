import QtQuick
import "../design"
import "../client"

// The house right now. First choice: the downstairs in 3D, live, and nothing else on it: lamps glow as they are
// switched and people walk about. It's a stack of stills (House.picture), so nothing 3D runs here. Until there are
// stills, or if "Floor plan" is chosen: a little live floor plan, what's on, and Home, Night or Away.
WidgetFrame {
    id: w
    readonly property var d: House.now
    readonly property var need: d ? d.attention.filter(function(a) { return a.level !== "info" }) : []
    readonly property int moving: d ? d.people.filter(function(p) { return !p.quiet }).length : 0
    readonly property bool roomy: height > 190
    signal openApp(string id)
    readonly property bool solid: look !== "plan" && !!House.picture
    title: solid ? "" : "Live Home"
    padding: solid ? 4 : Theme.s4 + 2
    border.color: danger ? Theme.critical : Theme.borderColor
    border.width: danger ? 3 : Theme.borderWidth
    readonly property bool danger: need.length > 0 && need[0].level === "danger"
    note: !d ? "" : !d.connected ? "" : moving === 0 ? "Nobody moving" : moving === 1 ? "1 person moving" : moving + " people moving"
    Component.onCompleted: House.watchers += 1
    Component.onDestruction: House.watchers -= 1
    Item {
        id: scene
        visible: w.solid; clip: true; anchors.fill: parent
        readonly property var p: House.picture
        readonly property real shape: p ? p.aspect : 1.4
        // as big as it goes; in a long low card it may run a little over the top and bottom
        readonly property real fitted: Math.min(width, height * shape)
        readonly property real wide: Math.min(fitted * 1.1, Math.max(width, height * shape))
        // Live Home's lighting choice: by the sun, always bright, or dark with lit rooms
        property real dark: w.d && w.d.light === "day" ? 0 : w.d && w.d.light === "lights" ? 1 : 1 - Sky.day
        Behavior on dark { NumberAnimation { duration: Theme.reduceMotion ? 0 : 2000 } }
        Item {
            id: stage
            width: scene.wide; height: width / scene.shape; anchors.centerIn: parent
            component Still: Image { anchors.fill: parent; asynchronous: true; smooth: true; mipmap: true; fillMode: Image.Stretch }
            Still { source: w.solid ? House.still("day") : ""; opacity: scene.dark < 0.97 ? 1 : 0; retainWhileLoading: true }
            Still { source: w.solid ? House.still("night") : ""; opacity: scene.dark; retainWhileLoading: true }
            Repeater {
                model: w.solid && scene.p ? HomeStore.kind("light").filter(function(d) { return scene.p.lamps[d.id] !== undefined }).map(function(d) { return d.id }) : []
                Still {
                    readonly property var d: HomeStore.find(modelData)
                    readonly property bool on: !!d && HomeStore.lit().some(function(l) { return l.id === modelData })
                    property string c: "ffc774"
                    function tint() { if (on) c = String(HomeStore.lampColor(d)).slice(-6) }
                    onOnChanged: tint(); onDChanged: tint(); Component.onCompleted: tint()
                    source: w.solid && (on || opacity > 0) ? House.still("lamp" + scene.p.lamps[modelData], c) : ""
                    opacity: !on ? 0 : (0.3 + 0.7 * (d.state.brightness === undefined ? 100 : d.state.brightness) / 100) * (0.35 + 0.65 * scene.dark)
                    Behavior on opacity { NumberAnimation { duration: Theme.reduceMotion ? 0 : 450 } }
                    visible: opacity > 0
                }
            }
            Repeater {
                model: w.solid && w.d ? w.d.people.filter(function(q) { return q.floor === scene.p.floor }).map(function(q) { return q.id }) : []
                Item {
                    id: who
                    readonly property var q: (w.d ? w.d.people.filter(function(x) { return x.id === modelData })[0] : null) || was
                    property var was: null
                    onQChanged: if (q) was = q
                    readonly property point foot: q ? House.spot(q.x, q.y) : Qt.point(0, 0)
                    readonly property point crown: q ? House.spot(q.x, q.y, "head") : Qt.point(0, 0)
                    property real fx: foot.x * stage.width; property real fy: foot.y * stage.height
                    readonly property real tall: Math.max(10, (foot.y - crown.y) * stage.height)
                    Behavior on fx { enabled: !Theme.reduceMotion; NumberAnimation { duration: 950 } }
                    Behavior on fy { enabled: !Theme.reduceMotion; NumberAnimation { duration: 950 } }
                    x: fx; y: fy; opacity: q && q.quiet ? 0.4 : 1
                    Rectangle { id: ring; anchors.centerIn: parent; width: who.tall * 0.8; height: width * 0.55; radius: height / 2; color: "#406AA5FF"; border.color: "#8DBBFF"; border.width: 1.5 }
                    Rectangle { width: who.tall * 0.34; height: who.tall * 0.74; radius: width / 2; x: -width / 2; y: -height; color: "#5C9BFF" }
                    Rectangle { width: who.tall * 0.3; height: width; radius: width / 2; x: -width / 2; y: -who.tall - height * 0.1; color: "#8DBBFF" }
                }
            }
        }
    }
    Column {
        id: facts
        visible: !w.solid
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
        visible: !w.solid && !!House.plan && (w.width > 480 || w.height > 300 || w.height < 170)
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
