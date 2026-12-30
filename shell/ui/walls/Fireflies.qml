import QtQuick

// Little lights that wander: fireflies over a meadow, or embers rising from a fire
Item {
    id: w
    property bool moving: true
    property string variant: "fireflies"
    readonly property bool embers: variant === "embers"
    Rectangle { anchors.fill: parent; gradient: Gradient { GradientStop { position: 0; color: w.embers ? "#0B0605" : "#050B12" } GradientStop { position: 1; color: w.embers ? "#3A1408" : "#0F2A22" } } }
    Stars { visible: !w.embers; anchors.fill: parent; moving: w.moving; low: 0.6; count: 260 }
    Glow { visible: w.embers; size: w.width * 1.1; x: w.width / 2 - size / 2; y: w.height * 1.08 - size / 2; tint: "#FF6A1F"; strength: 0.6 }
    Hills { visible: !w.embers; anchors.fill: parent; far: "#0E2420"; near: "#04090A"; tall: 0.33; seed: 8 }
    Repeater { model: w.embers ? 46 : 34
        Item {
            id: f
            readonly property real a: ((index * 7919) % 1009) / 1009
            readonly property real b: ((index * 104729) % 997) / 997
            property real t: b
            x: a * w.width + Math.sin(t * 6.28 * 2 + index) * 60
            y: w.embers ? w.height * (1.05 - (t % 1) * 1.1) : w.height * (0.42 + b * 0.5) + Math.cos(t * 6.28 * 3 + index) * 34
            opacity: w.embers ? Math.max(0, 1 - (t % 1)) : 0.35 + 0.65 * Math.abs(Math.sin(t * 6.28 * 2 + index * 2))
            NumberAnimation on t { from: f.b; to: f.b + 1; duration: w.embers ? 9000 + f.a * 12000 : 22000 + f.a * 20000; loops: Animation.Infinite; running: w.moving }
            Glow { size: w.embers ? 14 + f.a * 20 : 30 + f.a * 34; x: -size / 2; y: -size / 2; tint: w.embers ? "#FF9A3D" : "#E9FF8A"; strength: 0.85 }
            Rectangle { width: w.embers ? 2.5 : 3.5; height: width; radius: width / 2; x: -width / 2; y: -width / 2; color: w.embers ? "#FFE0B0" : "#FBFFE0" } } }
}
