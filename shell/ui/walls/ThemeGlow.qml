import QtQuick
import "../../design"

// Adaptive: soft light in whatever colours the theme uses. Change the theme and this changes with it.
Item {
    id: w
    property bool moving: true
    readonly property real k: Theme.mode === "light" ? 0.5 : 0.34
    Rectangle { anchors.fill: parent; color: Theme.background }
    Repeater { model: [[0.16, 0.2, 1.3, 0], [0.84, 0.14, 1.1, 1], [0.7, 0.92, 1.4, 2], [0.18, 0.95, 1.0, 3]]
        Drift { x: w.width * modelData[0]; y: w.height * modelData[1]; moving: w.moving; dx: w.width * 0.09; dy: w.height * 0.12; time: 42000 + index * 9000; phase: index * 1.7
            Glow { size: w.height * modelData[2]; x: -size / 2; y: -size / 2; strength: w.k; tint: index === 0 ? Theme.accent : Theme.mix(Theme.hue(modelData[3]), Theme.accent, 0.35) } } }
}
