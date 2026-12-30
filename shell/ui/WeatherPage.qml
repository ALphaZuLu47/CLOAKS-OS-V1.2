import QtQuick
import "AppGlyphs.js" as G
import "../design"
import "../client"

// The whole sky: now, the next hours as a curve, and the days ahead.
Item {
    id: p
    signal back()
    readonly property var w: Sky.now
    readonly property bool plain: Theme.restrained || Theme.hardShadow
    readonly property color ink: plain ? Theme.textPrimary : "#FFFFFF"
    readonly property color soft: plain ? Theme.textSecondary : "#DDFFFFFF"
    readonly property color glass: plain ? Theme.card : "#24FFFFFF"
    Component.onCompleted: Sky.load()
    Rectangle { anchors.fill: parent; color: Theme.background
        Rectangle { visible: !p.plain; anchors.fill: parent; gradient: Gradient { GradientStop { position: 0; color: Sky.colors[0] } GradientStop { position: 1; color: Sky.colors[1] } } } }
    IconButton { x: Theme.s5; y: 12; icon: "back"; onClicked: p.back() }
    CText { x: Theme.s5 + 64; height: 72; verticalAlignment: Text.AlignVCenter; text: p.w ? p.w.location : "Weather"; role: "title"; color: p.ink }
    CText { visible: !p.w; anchors.centerIn: parent; text: Sky.error || "Loading…"; color: p.ink }
    Item {
        visible: !!p.w; x: Theme.s6; width: parent.width - Theme.s6 * 2; y: 72; height: parent.height - 72 - Theme.s4
        Row { id: top; width: parent.width; height: parent.height * 0.36; spacing: Theme.s5
            Image { width: 150; height: 150; sourceSize: Qt.size(300, 300); anchors.verticalCenter: parent.verticalCenter; source: p.w ? G.url("w-" + p.w.current.icon, String(p.ink)) : "" }
            Column { anchors.verticalCenter: parent.verticalCenter; spacing: -8
                CText { text: p.w ? Math.round(p.w.current.temperature) + "°" : ""; font.pixelSize: Math.round(132 * Theme.fontScale); font.weight: Theme.clockWeight; color: p.ink; lineHeight: 0.9 }
                CText { text: p.w ? p.w.current.condition + ", feels like " + Math.round(p.w.current.feels_like) + "°" : ""; role: "heading"; color: p.ink; font.weight: Font.Medium } }
            Item { width: parent.width - 150 - 420 - Theme.s5 * 2 - facts.width; height: 1 }
            Grid { id: facts; columns: 2; spacing: Theme.s2; anchors.verticalCenter: parent.verticalCenter
                Repeater { model: p.w ? [["Humidity", p.w.current.humidity + "%"], ["Wind", Math.round(p.w.current.wind) + " " + p.w.current.wind_unit], ["Sunrise", Api.fmtTime(p.w.daily[0].sunrise)], ["Sunset", Api.fmtTime(p.w.daily[0].sunset)]] : []
                    Rectangle { width: 160; height: 84; radius: Theme.radiusTile; color: p.glass; border.width: Theme.borderWidth; border.color: Theme.borderColor
                        Column { x: Theme.s4; anchors.verticalCenter: parent.verticalCenter; CText { text: modelData[0]; color: p.soft; font.pixelSize: Theme.sizeSmall + 1 } CText { text: modelData[1]; role: "heading"; color: p.ink } } } } } }
        // Hours, on a line that rises and falls with the temperature
        Rectangle { id: hours; anchors.top: top.bottom; width: parent.width; height: parent.height * 0.3; radius: Theme.radiusCard; color: p.glass; border.width: Theme.borderWidth; border.color: Theme.borderColor
            readonly property var h: p.w ? p.w.hourly : []
            readonly property real lo: h.reduce(function(a, x) { return Math.min(a, x.temperature) }, 999)
            readonly property real hi: h.reduce(function(a, x) { return Math.max(a, x.temperature) }, -999)
            function yOf(t) { return height * 0.5 - 14 - (hi > lo ? (t - lo) / (hi - lo) : 0.5) * height * 0.2 }
            Canvas { anchors.fill: parent
                property var src: hours.h
                onSrcChanged: requestPaint(); onWidthChanged: requestPaint()
                onPaint: { var c = getContext("2d"), h = hours.h, s = width / Math.max(1, h.length); c.reset(); if (!h.length) return
                    c.strokeStyle = Theme.fade(p.ink, 0.75); c.lineWidth = 3; c.lineJoin = "round"; c.beginPath()
                    h.forEach(function(x, i) { var X = s * (i + 0.5), Y = hours.yOf(x.temperature) + 26; if (!i) c.moveTo(X, Y); else { var q = s * (i - 0.5), Q = hours.yOf(h[i - 1].temperature) + 26; c.bezierCurveTo(q + s / 2, Q, X - s / 2, Y, X, Y) } }); c.stroke() } }
            Repeater { model: hours.h
                Item { x: hours.width / hours.h.length * index; width: hours.width / hours.h.length; height: hours.height
                    CText { anchors.horizontalCenter: parent.horizontalCenter; y: hours.yOf(modelData.temperature) - 2; text: Math.round(modelData.temperature) + "°"; color: p.ink; font.weight: Font.DemiBold }
                    Image { anchors.horizontalCenter: parent.horizontalCenter; y: hours.height - 74; width: 28; height: 28; sourceSize: Qt.size(56, 56); source: G.url("w-" + modelData.icon, String(p.ink)) }
                    CText { anchors.horizontalCenter: parent.horizontalCenter; y: hours.height - 40; color: p.soft; font.pixelSize: Theme.sizeSmall; text: index === 0 ? "Now" : Api.clock24() ? Qt.formatTime(new Date(modelData.time), "HH:mm") : Qt.formatTime(new Date(modelData.time), "h AP") } } } }
        Row { id: days; anchors.top: hours.bottom; anchors.topMargin: Theme.s3; anchors.bottom: credit.top; anchors.bottomMargin: Theme.s2; width: parent.width; spacing: Theme.s3
            Repeater { model: p.w ? p.w.daily : []
                Rectangle { width: (days.width - Theme.s3 * (p.w.daily.length - 1)) / p.w.daily.length; height: days.height; radius: Theme.radiusCard; color: p.glass; border.width: Theme.borderWidth; border.color: Theme.borderColor
                    Column { anchors.centerIn: parent; spacing: 2
                        CText { anchors.horizontalCenter: parent.horizontalCenter; text: index === 0 ? "Today" : Qt.formatDate(new Date(modelData.date + "T12:00"), "dddd"); color: p.ink; font.weight: Font.Medium }
                        Image { anchors.horizontalCenter: parent.horizontalCenter; width: 44; height: 44; sourceSize: Qt.size(88, 88); source: G.url("w-" + modelData.icon, String(p.ink)) }
                        CText { anchors.horizontalCenter: parent.horizontalCenter; text: Math.round(modelData.high) + "°  " + Math.round(modelData.low) + "°"; role: "heading"; color: p.ink }
                        CText { anchors.horizontalCenter: parent.horizontalCenter; text: "Rain " + modelData.precip_chance + "%"; color: p.soft; font.pixelSize: Theme.sizeSmall } } } } }
        CText { id: credit; anchors.bottom: parent.bottom; text: p.w ? p.w.attribution + (p.w.stale ? ". Offline, from " + p.w.age_minutes + " min ago" : "") : ""; role: "small"; color: p.soft }
    }
}
