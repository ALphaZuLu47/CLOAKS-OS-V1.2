import QtQuick
import "../design"
import "../client"

// Every light in a room at once: one tall slider, whites and colours.
Rectangle {
    id: r
    property var lights: []
    property string label: ""
    readonly property var on: lights.filter(function(d) { return d.available && d.state.power })
    readonly property int level: on.length ? Math.round(on.reduce(function(a, d) { return a + HomeStore.percent(d) }, 0) / on.length) : 0
    readonly property bool anyColor: lights.some(function(d) { return d.caps.color })
    readonly property bool anyWhite: lights.some(function(d) { return d.caps.color_temp })
    readonly property color tone: on.length ? (Theme.restrained ? Theme.accent : HomeStore.lampColor(on[0])) : Theme.lamp
    function send(cap, change) { r.lights.forEach(function(d) { if (d.available && d.caps[cap]) HomeStore.set(d.id, Object.assign({}, change)) }) }
    readonly property bool low: height < 190           // not tall enough for words above the slider
    radius: Theme.radiusTile; color: Theme.tile
    border.width: Theme.borderWidth; border.color: Theme.borderColor
    Column { x: Theme.s4; y: Theme.s3; spacing: 0; width: parent.width - Theme.s4 * 2
        CText { text: r.label || "Lights"; font.weight: Font.DemiBold; width: parent.width }
        CText { text: r.on.length ? r.on.length + " on, " + r.level + "%" : "All off"; secondary: true; font.pixelSize: Theme.sizeSmall + 1 } }
    Row { x: r.low ? r.width - width - Theme.s4 : (r.width - width) / 2; anchors.top: parent.top; anchors.topMargin: r.low ? Theme.s3 : 62; anchors.bottom: parent.bottom; anchors.bottomMargin: r.low ? Theme.s3 : Theme.s4; spacing: Theme.s4
        Pill { height: parent.height; width: r.low ? 60 : Math.min(84, height * 0.5); value: r.level; on: r.on.length > 0; color: r.tone
               onTapped: { var v = r.on.length === 0; r.send("power", { power: v }) }
               onReleased: (v) => v < 2 ? r.send("power", { power: false }) : r.send("brightness", { brightness: v }) }
        Swatches { visible: (r.anyColor || r.anyWhite) && dot >= 20; anchors.verticalCenter: parent.verticalCenter; columns: 3; whites: r.anyWhite; colours: r.anyColor
                   dot: Math.min(40, (r.height - (r.low ? 24 : 96)) / 3 - 6, (r.width - (r.low ? 210 : 140)) / 3 - 8)
                   onPicked: (c) => r.send(c.color ? "color" : "color_temp", c) } }
}
