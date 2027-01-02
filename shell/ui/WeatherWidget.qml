import QtQuick
import "AppGlyphs.js" as G
import "../design"
import "../client"

// The sky as it is now, with the next hours and days as the card grows.
WidgetFrame {
    id: w
    readonly property var wx: Sky.now
    readonly property bool tall: height > 300
    readonly property bool big: width > 480
    // white words need a sky that isn't too pale (an overcast noon is)
    function deep(c) { c = Qt.color(c); for (var i = 0; i < 14 && Theme.luminance(c) > 0.2; i++) c = Theme.mix(c, "#0E1420", 0.12); return c }
    wash: look !== "" || Theme.restrained || Theme.hardShadow ? null : [deep(Sky.colors[0]), deep(Sky.colors[1])]
    own: Theme.hue(0)
    readonly property color ink: dressed ? "#FFFFFF" : Theme.textPrimary
    readonly property color soft: dressed ? "#DDFFFFFF" : Theme.textSecondary
    Column {
        visible: !!w.wx; width: parent.width; spacing: w.tall ? Theme.s4 : Theme.s2
        Item { width: parent.width; height: Math.max(deg.height, right.height)
            Column { id: deg; spacing: -2
                CText { text: w.wx ? w.wx.location.split(",")[0] : ""; color: w.ink; font.weight: Font.DemiBold; font.pixelSize: Theme.sizeSmall + 2 }
                CText { text: w.wx ? Math.round(w.wx.current.temperature) + "°" : ""; color: w.ink; role: "hero"; font.weight: Theme.clockWeight; font.pixelSize: Math.round((w.tall ? 76 : 56) * Theme.fontScale) } }
            Column { id: right; anchors.right: parent.right; spacing: 2
                Image { anchors.right: parent.right; width: 46; height: 46; sourceSize: Qt.size(92, 92); source: w.wx ? G.url("w-" + w.wx.current.icon, String(w.ink)) : "" }
                CText { anchors.right: parent.right; text: w.wx ? w.wx.current.condition : ""; color: w.ink; font.pixelSize: Theme.sizeSmall + 1 }
                CText { anchors.right: parent.right; text: w.wx && w.wx.daily.length ? "H " + Math.round(w.wx.daily[0].high) + "°  L " + Math.round(w.wx.daily[0].low) + "°" : ""; color: w.soft; font.pixelSize: Theme.sizeSmall + 1 } } }
        Rectangle { visible: w.height > 190; width: parent.width; height: 1; color: w.ink; opacity: 0.18 }
        Row { id: hours; visible: w.height > 190; width: parent.width
            readonly property int n: w.big ? 9 : 5
            Repeater { model: w.wx && hours.visible ? w.wx.hourly.slice(0, hours.n) : []
                Column { width: hours.width / hours.n; spacing: 2
                    CText { anchors.horizontalCenter: parent.horizontalCenter; color: w.soft; role: "small"; text: Api.clock24() ? Qt.formatTime(new Date(modelData.time), "HH") : Qt.formatTime(new Date(modelData.time), "h AP").replace(" ", "") }
                    Image { anchors.horizontalCenter: parent.horizontalCenter; width: 24; height: 24; sourceSize: Qt.size(48, 48); source: G.url("w-" + modelData.icon, String(w.ink)) }
                    CText { anchors.horizontalCenter: parent.horizontalCenter; color: w.ink; font.pixelSize: Theme.sizeSmall + 1; text: Math.round(modelData.temperature) + "°" } } } }
        Rectangle { visible: w.tall; width: parent.width; height: 1; color: w.ink; opacity: 0.18 }
        Column { visible: w.tall; width: parent.width; spacing: Theme.s2
            Repeater { model: w.wx && w.tall ? w.wx.daily.slice(1, 6) : []
                Item { width: parent.width; height: 26
                    CText { text: Qt.formatDate(new Date(modelData.date + "T12:00"), "ddd"); color: w.ink; width: 46; anchors.verticalCenter: parent.verticalCenter }
                    Image { x: 50; width: 24; height: 24; sourceSize: Qt.size(48, 48); source: G.url("w-" + modelData.icon, String(w.ink)) }
                    CText { x: 82; text: modelData.precip_chance >= 15 ? modelData.precip_chance + "%" : ""; color: w.soft; role: "small"; anchors.verticalCenter: parent.verticalCenter }
                    CText { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; color: w.ink; text: Math.round(modelData.low) + "°  " + Math.round(modelData.high) + "°" } } } }
    }
    CText { visible: !w.wx; text: Sky.error || "Loading the weather…"; color: w.ink; wrapMode: Text.WordWrap; width: parent.width }
    CText { visible: !!w.wx && w.wx.stale; anchors.bottom: parent.bottom; role: "small"; color: w.soft; text: w.wx && w.wx.stale ? "Offline, from " + w.wx.age_minutes + " min ago" : "" }
}
