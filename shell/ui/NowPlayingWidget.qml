import QtQuick
import "../design"
import "../client"

WidgetFrame {
    id: w
    readonly property var m: Media.current
    readonly property color c: m ? Theme.hueFor(m.artist || m.title) : Theme.raised
    wash: m && !Theme.restrained && !Theme.hardShadow ? [Theme.mix(c, "#101014", 0.35), Theme.mix(c, "#101014", 0.75)] : null
    readonly property color ink: dressed ? "#FFFFFF" : Theme.textPrimary
    title: m ? Media.sourceName() : "Music"
    Column {
        anchors.bottom: parent.bottom; width: parent.width; spacing: Theme.s2; visible: w.m !== null
        CText { text: w.m ? w.m.title : ""; role: "heading"; width: parent.width; color: w.ink }
        CText { text: w.m ? w.m.artist || "" : ""; visible: text !== ""; width: parent.width; color: w.dressed ? "#DDFFFFFF" : Theme.textSecondary }
        Rectangle { width: parent.width; height: 5; radius: 2.5; color: w.dressed ? "#40FFFFFF" : Theme.divider
            Rectangle { height: parent.height; radius: 2.5; color: w.dressed ? "#FFFFFF" : Theme.accent; width: w.m && w.m.length ? parent.width * Math.min(1, (w.m.position || 0) / w.m.length) : 0 } }
        MediaControls { buttonSize: 46; anchors.horizontalCenter: parent.horizontalCenter }
    }
    Column { visible: w.m === null; anchors.verticalCenter: parent.verticalCenter; width: parent.width; spacing: 2
        CText { text: "Nothing playing"; font.weight: Font.Medium } CText { text: "Tap to pick something"; secondary: true; font.pixelSize: Theme.sizeSmall + 1 } }
}
