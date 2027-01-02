import QtQuick
import "../design"
import "../client"

// Every size and every look of a widget, as small live previews. A tap puts it on the home screen straight away.
Sheet {
    id: s
    property Item home: null
    property int at: -1
    readonly property var it: { if (!home) return null; home.changes; var l = opened || at >= 0 ? home.arrangement() : []; return l[at] || null }
    readonly property string type: it ? it.type : ""
    readonly property string look: it && it.look ? it.look : ""
    function show(i) { at = i; open() }
    onVisibleChanged: if (!visible) at = -1             // the previews go once it has slid away
    sheetWidth: 1240
    sheetHeight: Math.min(parent ? parent.height * 0.92 : 700, col.implicitHeight + Theme.s6 + Theme.s5 * 2 + Theme.radiusCard)
    // sizes that come out the same here (a narrow screen) are shown once
    readonly property var choices: {
        var seen = {}, o = []; if (!type || !home) return o
        var all = ["s", "m", "t", "l", "x", "w"]
        all.forEach(function(z) { var w = home.span(z), h = home.rows({ type: s.type, size: z }); if (!seen[w + "x" + h] || (s.it && s.it.size === z)) { if (seen[w + "x" + h]) o = o.filter(function(q) { return q.w !== w || q.h !== h }); seen[w + "x" + h] = 1; o.push({ id: z, w: w, h: h }) } })
        return o
    }
    readonly property var names: ({ s: "Small", m: "Medium", t: "Tall", l: "Wide", x: "Large", w: "Full width" })
    // side by side: small over medium, tall, large, wide over full width
    readonly property var groups: [["s", "m"], ["t"], ["x"], ["l", "w"]].map(function(g) { return (choices || []).filter(function(z) { return g.indexOf(z.id) >= 0 }) }).filter(function(g) { return g.length })
    // one scale for all sizes, so they compare
    readonly property real k: { if (!home || !groups.length) return 0.3
        var across = groups.reduce(function(a, g) { return a + Math.max.apply(null, g.map(function(z) { return home.wide(z.w) })) }, 0)
        return Math.max(0.24, Math.min(0.42, (col.width - (Theme.s4 + 8) * groups.length - 4) / across)) }

    component Choice: Item {
        id: c
        property int across: 1
        property int down: 3
        property real zoom: s.k
        property string look: s.look
        property string name: ""
        property bool on: false
        signal picked()
        width: s.home.wide(across) * zoom + 8; height: s.home.high(down) * zoom + 8 + label.height + 2
        Rectangle { width: parent.width; height: parent.height - label.height - 2; radius: Theme.radiusCard * c.zoom + 6; color: "transparent"; border.width: c.on ? 3 : 1; border.color: c.on ? Theme.accent : Theme.divider }
        Item { x: 4; y: 4; width: s.home.wide(c.across) * c.zoom; height: s.home.high(c.down) * c.zoom
            Tile { home: s.home; type: s.type; look: c.look; preview: true; enabled: false
                   width: s.home.wide(c.across); height: s.home.high(c.down); scale: c.zoom; transformOrigin: Item.TopLeft } }
        CText { id: label; anchors.bottom: parent.bottom; width: parent.width; horizontalAlignment: Text.AlignHCenter; text: c.name; role: "small"; secondary: !c.on; font.weight: c.on ? Font.DemiBold : Font.Normal }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: c.picked() }
    }

    Flickable {
        anchors.fill: parent; contentHeight: col.implicitHeight; clip: true; boundsBehavior: Flickable.StopAtBounds
        Column {
            id: col
            width: parent.width; spacing: Theme.s3
            Item { width: parent.width; height: 44
                CText { text: "Size"; role: "title"; anchors.verticalCenter: parent.verticalCenter }
                CButton { text: "Done"; kind: "primary"; height: 44; anchors.right: parent.right; onClicked: s.close() } }
            Flow { width: parent.width; spacing: Theme.s4
                Repeater { model: s.groups
                    Column { spacing: Theme.s2
                        Repeater { model: modelData
                            Choice { across: modelData.w; down: modelData.h; name: s.names[modelData.id]; on: !!s.it && s.it.size === modelData.id; onPicked: s.home.change(s.at, { size: modelData.id }) } } } } }
            CText { text: "Look"; role: "title" }
            Flow { width: parent.width; spacing: Theme.s4
                Repeater { model: s.it ? s.home.looks(s.type) : []
                    Choice { readonly property var dims: s.it ? { w: s.home.span(s.it.size), h: s.home.rows(s.it) } : { w: 1, h: 3 }
                             across: dims.w; down: dims.h; look: modelData[0]; name: modelData[1]; on: s.look === modelData[0]
                             zoom: Math.min(s.k, 150 / s.home.high(dims.h), (col.width / Math.min(4, s.home.looks(s.type).length) - Theme.s4 - 8) / s.home.wide(dims.w))
                             onPicked: s.home.change(s.at, { look: modelData[0] }) } } }
        }
    }
}
