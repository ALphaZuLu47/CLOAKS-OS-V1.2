import QtQuick
import "../design"
import "../client"

// Media hub: Now Playing, the streaming web apps (in Google Chrome) and Podcasts.
Item {
    id: p
    signal back()
    signal openApp(string id)
    Component.onCompleted: Media.loadApps()
    function note(id) { var a = Media.apps.filter(function(x) { return x.id === id })[0]; return a && !a.ready ? a.note : "" }
    Rectangle { anchors.fill: parent; color: Theme.background }
    Column {
        anchors.fill: parent; anchors.margins: Theme.s6; anchors.topMargin: Theme.s3
        spacing: Theme.s5
        PageHeader { app: "cloak.media"; title: "Media"; subtitle: "Music, podcasts, video and the web"; onBack: p.back() }
        Card {
            visible: Media.current !== null
            width: parent.width; height: 150
            readonly property color c: Media.current ? Theme.hueFor(Media.current.artist || Media.current.title) : Theme.card
            wash: Theme.restrained || Theme.hardShadow ? null : [Theme.mix(c, "#101014", 0.35), Theme.mix(c, "#101014", 0.72)]
            Row { anchors.verticalCenter: parent.verticalCenter; spacing: Theme.s5; width: parent.width
                Rectangle { width: 72; height: 72; radius: Theme.radiusControl; color: Theme.raised
                    Icon { anchors.centerIn: parent; name: Media.sourceName() === "Podcasts" ? "mic" : "music"; size: 32 } }
                Column { width: parent.width - 72 - 220 - Theme.s5 * 2; spacing: Theme.s1; anchors.verticalCenter: parent.verticalCenter
                    CText { text: Media.current ? Media.current.title : ""; role: "heading"; width: parent.width }
                    CText { text: Media.current ? (Media.current.artist || "") + " · " + Media.sourceName() : ""; secondary: true; width: parent.width } }
                MediaControls { buttonSize: 56; anchors.verticalCenter: parent.verticalCenter }
            }
        }
        Grid {
            columns: 5; spacing: Theme.s4
            Repeater {
                model: [["spotify", "music", "Spotify", "Web player in Chrome"], ["apple-music", "music", "Apple Music", "Web player in Chrome"],
                        ["youtube", "video", "YouTube", "In Chrome"], ["cloak.podcasts", "mic", "Podcasts", "Built into CLOAK"],
                        ["chrome", "globe", "Google Chrome", "Full browser"]]
                Card {
                    width: (p.width - Theme.s6 * 2 - Theme.s4 * 4) / 5; height: 200; clickable: true; readonly property color c: ({ spotify: "#1DB954", "apple-music": "#FA4B62", youtube: "#FF3B30", "cloak.podcasts": "#B26BFF", chrome: "#5B9BFF" })[modelData[0]]
                    wash: Theme.restrained || Theme.hardShadow ? null : [Theme.mix(Theme.card, c, 0.36), Theme.mix(Theme.card, c, 0.08)]
                    onClicked: p.openApp(modelData[0])
                    AppIcon { size: 72; appId: modelData[0]; label: modelData[2]; official: modelData[0] !== "cloak.podcasts" }
                    Column { anchors.bottom: parent.bottom; width: parent.width
                        CText { text: modelData[2]; role: "heading"; width: parent.width }
                        CText { text: p.note(modelData[0]) || modelData[3]; role: "small"; width: parent.width; wrapMode: Text.WordWrap
                                color: p.note(modelData[0]) ? Theme.warning : Theme.textSecondary } }
                }
            }
        }
        CText { width: parent.width; wrapMode: Text.WordWrap; role: "small"; muted: true
                text: "Spotify, Apple Music and YouTube are their own web players in Google Chrome. Press the title bar's minimize button to come back; the music keeps playing." }
    }
}
