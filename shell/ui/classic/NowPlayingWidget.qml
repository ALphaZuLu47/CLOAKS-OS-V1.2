import QtQuick
import "../../design"
import "../../client"

WidgetFrame {
    id: w
    title: "Now playing"
    icon: "music"
    Column {
        width: parent.width
        spacing: Theme.s2
        visible: Media.current !== null
        CText { text: Media.current ? Media.current.title : ""; role: "heading"; font.weight: Font.Medium; width: parent.width }
        CText { text: Media.current ? (Media.current.artist ? Media.current.artist + " · " : "") + Media.sourceName() : ""; role: "small"; secondary: true; width: parent.width }
        Rectangle { width: parent.width; height: 4; radius: 2; color: Theme.divider
            Rectangle { height: parent.height; radius: 2; color: Theme.accent
                width: Media.current && Media.current.length ? parent.width * Math.min(1, (Media.current.position || 0) / Media.current.length) : 0 } }
        MediaControls { buttonSize: 44 }
    }
    CText { visible: Media.current === null; text: "Nothing playing. Tap to open Media."; secondary: true; width: parent.width; wrapMode: Text.WordWrap }
}
