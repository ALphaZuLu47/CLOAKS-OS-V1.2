import QtQuick
import "../../design"
import "../../client"

WidgetFrame {
    id: w
    title: "Weather"
    icon: "location"
    property var wx: null
    property string error: ""
    function load() {
        Api.get("/weather", function(ok, d) { if (ok) { w.wx = d; w.error = "" } else w.error = d.detail })
    }
    Component.onCompleted: load()
    Timer { interval: 10 * 60 * 1000; running: true; repeat: true; onTriggered: w.load() }
    Connections { target: Api; function onEvent(topic, data) { if (topic === "system.setting.changed" && (data.key.indexOf("weather") === 0 || data.key === "locale.units")) w.load() } }

    Column {
        visible: w.wx !== null
        width: parent.width
        spacing: Theme.s2
        Row {
            spacing: Theme.s4
            Icon { name: w.wx ? "w-" + w.wx.current.icon : ""; size: 56; anchors.verticalCenter: parent.verticalCenter }
            CText { text: w.wx ? Math.round(w.wx.current.temperature) + "°" : ""; role: "hero"
                    anchors.verticalCenter: parent.verticalCenter }
        }
        CText { text: w.wx ? w.wx.current.condition + " · " + w.wx.location : ""; width: parent.width }
        CText {
            role: "small"; secondary: true; width: parent.width
            text: w.wx && w.wx.daily.length
                  ? "High " + Math.round(w.wx.daily[0].high) + "°  Low " + Math.round(w.wx.daily[0].low) + "°  ·  Rain " + w.wx.daily[0].precip_chance + "%"
                  : ""
        }
        CText { visible: w.wx && w.wx.stale; role: "small"; color: Theme.warning
                text: w.wx && w.wx.stale ? "Offline · updated " + w.wx.age_minutes + " min ago" : "" }
    }
    CText { visible: w.wx === null; text: w.error || "Loading…"; secondary: true; wrapMode: Text.WordWrap
            width: parent.width }
}
