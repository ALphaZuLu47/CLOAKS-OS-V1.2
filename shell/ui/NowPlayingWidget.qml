import QtQuick
import "../design"
import "../client"

// What's playing, in any app: the cover, where it is in the song, and the controls. A tap opens that app.
WidgetFrame {
    id: w
    readonly property var m: Media.current
    readonly property color c: m ? Theme.hueFor(m.artist || m.title) : Theme.raised
    wash: look === "" && m && !Theme.restrained && !Theme.hardShadow ? [Theme.mix(c, "#101014", 0.35), Theme.mix(c, "#101014", 0.75)] : null
    readonly property color ink: dressed ? "#FFFFFF" : Theme.textPrimary
    readonly property bool side: width > 300 && height < 300            // the cover beside the words, or above them
    readonly property int cover: side ? area.height : Math.min(area.width, area.height - 150)
    property alias area: box
    title: height < 170 || !m ? (m ? "" : "Music") : Media.sourceName()
    Item { id: box; anchors.fill: parent; visible: w.m !== null
        Item { id: art; width: w.cover; height: width; visible: width > 50; x: w.side ? 0 : (parent.width - width) / 2
            Rectangle { anchors.fill: parent; radius: Theme.radiusTile; color: w.dressed ? "#22FFFFFF" : Theme.tile; Icon { anchors.centerIn: parent; name: Media.app === "cloak.podcasts" ? "mic" : Media.app === "youtube" ? "video" : "music"; size: Math.min(40, parent.width * 0.4) } }
            Image { anchors.fill: parent; source: Media.art; visible: status === Image.Ready; asynchronous: true; smooth: true; mipmap: true; fillMode: Image.PreserveAspectCrop; sourceSize: Qt.size(512, 512) } }
        Column {
            x: w.side && art.visible ? art.width + Theme.s4 : 0; width: parent.width - x; spacing: w.height < 170 ? 2 : Theme.s2
            y: w.side ? (parent.height - height) / 2 : parent.height - height
            CText { text: w.m ? w.m.title : ""; role: "heading"; width: parent.width; color: w.ink; elide: Text.ElideRight }
            CText { text: !w.m ? "" : w.title !== "" ? w.m.artist || "" : [w.m.artist, Media.sourceName()].filter(function(x) { return !!x }).join(" · "); visible: text !== ""; width: parent.width; elide: Text.ElideRight; color: w.dressed ? "#DDFFFFFF" : Theme.textSecondary }
            Rectangle { width: parent.width; height: 5; radius: 2.5; visible: !!w.m && !!w.m.length; color: w.dressed ? "#40FFFFFF" : Theme.divider
                Rectangle { height: parent.height; radius: 2.5; color: w.dressed ? "#FFFFFF" : Theme.accent; width: w.m && w.m.length ? parent.width * Math.min(1, (w.m.position || 0) / w.m.length) : 0 } }
            MediaControls { buttonSize: w.height < 170 ? 40 : 46; enabled: !w.editing; anchors.horizontalCenter: parent.horizontalCenter }
        }
    }
    Column { visible: w.m === null; anchors.verticalCenter: parent.verticalCenter; width: parent.width; spacing: 2
        CText { text: "Nothing playing"; font.weight: Font.Medium } CText { text: "Tap to pick something"; secondary: true; font.pixelSize: Theme.sizeSmall + 1 } }
}
