import QtQuick
import ".." as Up
import "../../design"
import "../../client"

WidgetFrame {
    id: w
    title: "Media"
    icon: "music"
    signal openApp(string id)
    Row {
        id: tiles
        width: parent.width
        spacing: 0
        Repeater {
            model: [["spotify", "music", "Spotify"], ["apple-music", "music", "Apple Music"], ["youtube", "video", "YouTube"],
                    ["cloak.podcasts", "mic", "Podcasts"], ["chrome", "globe", "Chrome"]]
            Column {
                width: tiles.width / 5; spacing: Theme.s1
                Up.AppIcon { anchors.horizontalCenter: parent.horizontalCenter; size: 52; appId: modelData[0]; label: modelData[2]
                          official: modelData[0] !== "cloak.podcasts"
                          MouseArea { anchors.fill: parent; onClicked: w.openApp(modelData[0]) } }
                CText { text: modelData[2]; role: "small"; secondary: true; width: parent.width; horizontalAlignment: Text.AlignHCenter }
            }
        }
    }
}
