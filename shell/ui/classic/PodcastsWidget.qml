import QtQuick
import "../../design"
import "../../client"

WidgetFrame {
    id: w
    title: "Podcasts"
    icon: "mic"
    property var latest: null    // {show, episode}
    function load() {
        Api.get("/media/podcasts", function(ok, subs) {
            if (!ok || !subs.length) { w.latest = null; return }
            Api.get("/media/podcasts/" + subs[0].id + "/episodes", function(ok2, d) {
                if (ok2 && d.episodes.length) w.latest = { show: d, episode: d.episodes[0] } })
        })
    }
    Component.onCompleted: load()
    Connections { target: Api; function onEvent(topic) { if (topic === "media.podcast.subscribed") w.load() } }
    Column {
        width: parent.width; spacing: Theme.s2; visible: w.latest !== null
        CText { text: w.latest ? w.latest.episode.title : ""; width: parent.width }
        CText { text: w.latest ? w.latest.show.title + " · latest" : ""; role: "small"; secondary: true; width: parent.width }
        CButton { height: 40; icon: "play"; text: "Play"; kind: "primary"
            onClicked: Api.post("/media/play", { podcast_id: w.latest.show.id, guid: w.latest.episode.guid }, function() { Media.refresh() }) }
    }
    CText { visible: w.latest === null; text: "No subscriptions yet"; secondary: true }
}
