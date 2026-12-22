import QtQuick
import "../design"
import "../client"

// CLOAK's own podcast player: shows from Apple's public directory, episodes from RSS.
Item {
    id: p
    signal back()
    property var subs: []
    property var results: null
    property var show: null          // episodes view
    property string error: ""
    function load() { Api.get("/media/podcasts", function(ok, d) { if (ok) p.subs = d }) }
    Component.onCompleted: load()
    function search(q) {
        p.error = ""
        Api.get("/media/podcasts/search?q=" + encodeURIComponent(q), function(ok, d) { if (ok) p.results = d; else p.error = d.detail })
    }
    function openShow(s) {
        p.error = ""
        Api.get("/media/podcasts/" + s.id + "/episodes", function(ok, d) { if (ok) p.show = d; else p.error = d.detail })
    }
    Rectangle { anchors.fill: parent; color: Theme.background }
    Column {
        anchors.fill: parent; anchors.margins: Theme.s6; anchors.topMargin: Theme.s3
        spacing: Theme.s4
        PageHeader { title: p.show ? p.show.title : "Podcasts"; subtitle: p.show ? p.show.author : "Search Apple's podcast directory"
                     onBack: { if (p.show) p.show = null; else p.back() }
            CButton { visible: !!p.show; text: "Unsubscribe"; kind: "quiet"
                      onClicked: Api.del("/media/podcasts/" + p.show.id, function() { p.show = null; p.load() }) } }
        Row { visible: !p.show; spacing: Theme.s3; width: parent.width
            Field { id: q; width: parent.width - 260; placeholderText: "Search podcasts"; onAccepted: p.search(text) }
            CButton { text: "Search"; kind: "primary"; onClicked: p.search(q.text) }
            CButton { visible: p.results !== null; text: "Clear"; kind: "quiet"; onClicked: { p.results = null; q.text = "" } } }
        CText { visible: p.error !== ""; text: p.error; color: Theme.warning; width: parent.width; wrapMode: Text.WordWrap }
        // Shows: search results or subscriptions
        Flickable {
            visible: !p.show; width: parent.width; height: parent.height - 200; clip: true; contentHeight: grid.height
            Grid { id: grid; columns: 3; spacing: Theme.s4; width: parent.width
                Repeater { model: p.results !== null ? p.results : p.subs
                    Card { width: (grid.width - Theme.s4 * 2) / 3; height: 132; clickable: true
                        onClicked: p.results !== null
                                   ? Api.post("/media/podcasts", modelData, function(ok, d) { if (ok) { p.results = null; p.load(); p.openShow(d) } })
                                   : p.openShow(modelData)
                        Row { spacing: Theme.s4; width: parent.width
                            Rectangle { width: 64; height: 64; radius: Theme.radiusControl; color: Theme.raised; clip: true
                                Image { anchors.fill: parent; source: modelData.artwork || ""; fillMode: Image.PreserveAspectCrop; asynchronous: true }
                                Icon { anchors.centerIn: parent; name: "mic"; visible: !modelData.artwork } }
                            Column { width: parent.width - 80
                                CText { text: modelData.title; role: "heading"; width: parent.width; wrapMode: Text.WordWrap; maximumLineCount: 2 }
                                CText { text: modelData.author + (p.results !== null ? " · tap to subscribe" : ""); role: "small"; secondary: true; width: parent.width } } } } } }
            CText { visible: p.results === null && p.subs.length === 0; text: "No subscriptions yet. Search for a show you like."; secondary: true }
        }
        // Episodes
        ListView {
            visible: !!p.show; width: parent.width; height: parent.height - 120; clip: true; spacing: Theme.s2
            model: p.show ? p.show.episodes : []
            delegate: Card { width: ListView.view.width; height: 84; padding: Theme.s4
                Column { anchors.verticalCenter: parent.verticalCenter; width: parent.width - 160
                    CText { text: modelData.title; width: parent.width }
                    CText { text: (modelData.duration ? Math.round(modelData.duration / 60) + " min · " : "") + modelData.published.slice(0, 16); role: "small"; secondary: true } }
                CButton { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; icon: "play"; text: "Play"; kind: "primary"
                    onClicked: Api.post("/media/play", { podcast_id: p.show.id, guid: modelData.guid }, function(ok, d) { if (!ok) p.error = d.detail; Media.refresh() }) } }
        }
    }
}
