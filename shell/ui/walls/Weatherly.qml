import QtQuick

// Rain on a dark window, or snow over the hills
Item {
    id: w
    property bool moving: true
    property string variant: "rain"
    readonly property bool snow: variant === "snow"
    Rectangle { anchors.fill: parent; gradient: Gradient { GradientStop { position: 0; color: w.snow ? "#0E1A2E" : "#0A0F16" } GradientStop { position: 1; color: w.snow ? "#3C5575" : "#1A2632" } } }
    // Lights of a street, out of focus
    Repeater { model: w.snow ? 0 : 15
        Glow { readonly property real a: ((index * 7919) % 1009) / 1009; size: 90 + (index * 47) % 150; x: a * w.width - size / 2; y: w.height * (0.5 + ((index * 331) % 100) / 260) - size / 2; tint: ["#FFB45C", "#FF7A5C", "#6FB2FF", "#FFD79A", "#5CE0C0"][index % 5]; strength: 0.5 } }
    Hills { visible: w.snow; anchors.fill: parent; far: "#8FA8C4"; near: "#DCE6F1"; tall: 0.3 }
    Falling { anchors.fill: parent; moving: w.moving; kind: w.variant }
}
