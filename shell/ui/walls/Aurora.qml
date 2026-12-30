import QtQuick

// Northern lights over a dark ridge
Item {
    id: w
    property bool moving: true
    Rectangle { anchors.fill: parent; gradient: Gradient { GradientStop { position: 0; color: "#040914" } GradientStop { position: 0.7; color: "#0A1F2C" } GradientStop { position: 1; color: "#0E2B33" } } }
    Stars { anchors.fill: parent; moving: w.moving; low: 0.8 }
    Repeater { model: 9
        Drift { readonly property real u: index / 8; x: w.width * (0.02 + u * 0.96); y: w.height * (0.36 - Math.sin(u * 5) * 0.09); moving: w.moving; dx: w.width * 0.05; dy: w.height * 0.045; time: 15000 + (index * 3700) % 11000; phase: index * 0.9
            Glow { size: w.height * 0.42; tall: w.height * 0.95; x: -size / 2; y: -tall * 0.6; strength: 0.44; tint: ["#35F2A0", "#2BD9B0", "#5BF08A", "#8A6BFF"][index % 4] } } }
    Hills { anchors.fill: parent; far: "#0A1A22"; near: "#03070B"; tall: 0.27; seed: 5 }
}
