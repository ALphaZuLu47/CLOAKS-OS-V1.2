import QtQuick
import ".." as Up
import "../../design"
import "../../client"

Item {
    id: p
    signal back()
    property var w: null
    property string error: ""
    Component.onCompleted: Api.get("/weather", function(ok, d) { if (ok) p.w = d; else p.error = d.detail })
    Rectangle { anchors.fill: parent; color: Theme.background }
    Column {
        anchors.fill: parent; anchors.margins: Theme.s6; anchors.topMargin: Theme.s3
        spacing: Theme.s5
        Up.PageHeader { title: p.w ? p.w.location : "Weather"; subtitle: p.w && p.w.stale ? "Offline · last updated " + p.w.age_minutes + " min ago" : ""
                     onBack: p.back() }
        CText { visible: !p.w; text: p.error || "Loading…"; secondary: true }
        Row { visible: !!p.w; spacing: Theme.s6
            Icon { name: p.w ? "w-" + p.w.current.icon : ""; size: 120 }
            Column { anchors.verticalCenter: parent.verticalCenter
                CText { text: p.w ? Math.round(p.w.current.temperature) + p.w.temperature_unit : ""; role: "display" }
                CText { text: p.w ? p.w.current.condition + " · feels like " + Math.round(p.w.current.feels_like) + "°" : ""; role: "heading"; font.weight: Font.Normal }
                CText { text: p.w ? "Humidity " + p.w.current.humidity + "% · Wind " + Math.round(p.w.current.wind) + " " + p.w.current.wind_unit : ""; secondary: true } } }
        Row { visible: !!p.w; spacing: Theme.s3
            Repeater { model: p.w ? p.w.hourly : []
                Column { width: 84; spacing: Theme.s2
                    CText { text: Api.fmtTime(modelData.time); role: "small"; secondary: true; anchors.horizontalCenter: parent.horizontalCenter }
                    Icon { name: "w-" + modelData.icon; size: 28; anchors.horizontalCenter: parent.horizontalCenter }
                    CText { text: Math.round(modelData.temperature) + "°"; anchors.horizontalCenter: parent.horizontalCenter } } } }
        Row { visible: !!p.w; spacing: Theme.s3
            Repeater { model: p.w ? p.w.daily : []
                Card { width: 186; height: 170; padding: Theme.s4
                    Column { spacing: Theme.s2; anchors.horizontalCenter: parent.horizontalCenter
                        CText { text: index === 0 ? "Today" : Qt.formatDate(new Date(modelData.date + "T12:00"), "dddd"); anchors.horizontalCenter: parent.horizontalCenter }
                        Icon { name: "w-" + modelData.icon; size: 40; anchors.horizontalCenter: parent.horizontalCenter }
                        CText { text: Math.round(modelData.high) + "° / " + Math.round(modelData.low) + "°"; role: "heading"; anchors.horizontalCenter: parent.horizontalCenter }
                        CText { text: "Rain " + modelData.precip_chance + "%"; role: "small"; secondary: true; anchors.horizontalCenter: parent.horizontalCenter } } } } }
        CText { visible: !!p.w; text: p.w ? p.w.attribution : ""; role: "small"; muted: true }
    }
}
