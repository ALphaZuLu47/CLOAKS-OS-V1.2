import QtQuick
import "../../client" as C

// Adaptive: the real sky where you live. Sunrise, daylight, sunset and stars follow the clock; clouds, rain and snow follow the weather.
Item {
    id: w
    property bool moving: true
    readonly property string kind: C.Sky.kind
    readonly property bool dull: ["cloudy", "rain", "drizzle", "storm", "fog", "snow", "sleet"].indexOf(kind) >= 0
    readonly property real sunAt: Math.max(0, Math.min(1, (C.Sky.minute - C.Sky.up) / Math.max(1, C.Sky.down - C.Sky.up)))
    Rectangle { anchors.fill: parent; gradient: Gradient { GradientStop { position: 0; color: Qt.darker(C.Sky.colors[0], 1.25) } GradientStop { position: 0.6; color: C.Sky.colors[1] } GradientStop { position: 1; color: Qt.lighter(C.Sky.colors[1], 1.12) } } }
    Stars { anchors.fill: parent; moving: w.moving && opacity > 0; low: 0.75; opacity: (1 - C.Sky.day) * (w.dull ? 0.15 : 1); visible: opacity > 0.02 }
    Glow { visible: C.Sky.day > 0.05 && !w.dull; size: w.height * 1.1; x: w.width * (0.08 + w.sunAt * 0.84) - size / 2; y: w.height * (0.72 - Math.sin(w.sunAt * Math.PI) * 0.6) - size / 2; tint: C.Sky.golden > 0.4 ? "#FFB37A" : "#FFF6DC"; strength: 0.85 }
    Item { visible: C.Sky.night && !w.dull; x: w.width * 0.76; y: w.height * 0.14
        Glow { size: 420; x: -210 + 32; y: -210 + 32; tint: "#C9D8FF"; strength: 0.35 }
        Rectangle { width: 64; height: 64; radius: 32; color: "#EDF1FB" } Rectangle { x: 14; y: 16; width: 12; height: 12; radius: 6; color: "#D5DBEA" } Rectangle { x: 36; y: 34; width: 15; height: 15; radius: 7.5; color: "#D9DFEC" } }
    Repeater { model: w.kind === "clear" ? 0 : w.dull ? 7 : 4
        Drift { moving: w.moving; dx: 220; dy: 14; time: 160000 + index * 23000; phase: index * 1.3; x: w.width * (((index * 0.37) + 0.1) % 1); y: w.height * (0.06 + (index % 4) * 0.11)
            Repeater { model: 4; Glow { size: 260 + (index * 83) % 170; x: index * 120 - 330; y: (index % 2) * 34 - 110; tint: C.Sky.night ? (w.dull ? "#59657A" : "#4C5878") : w.dull ? "#C6D0DA" : "#FFFFFF"; strength: w.dull ? 0.5 : 0.42 } } } }
    Loader { anchors.fill: parent; active: ["rain", "drizzle", "storm", "snow", "sleet"].indexOf(w.kind) >= 0
             sourceComponent: Falling { moving: w.moving; kind: w.kind === "snow" || w.kind === "sleet" ? "snow" : "rain"; count: w.kind === "drizzle" ? 34 : 80 } }
    Hills { anchors.fill: parent; far: Qt.darker(C.Sky.colors[1], 1.5); near: Qt.darker(C.Sky.colors[0], 2.6) }
}
