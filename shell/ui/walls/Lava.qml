import QtQuick

// Big slow shapes of light melting into each other
Item {
    id: w
    property bool moving: true
    property string variant: "violet"
    readonly property var pal: ({ violet: ["#0B0716", "#7A3BFF", "#FF3D9A", "#2F6BFF", "#B14DFF"], silver: ["#0A0A0C", "#8E939E", "#5C616C", "#C9CDD6", "#3F434C"], reef: ["#041316", "#12B5A6", "#1C6FE0", "#34E0A1", "#0A7FA8"], sunset: ["#14070D", "#FF7A3D", "#FF3D6E", "#FFB84D", "#8A2FD0"] })[variant]
    Rectangle { anchors.fill: parent; color: w.pal[0] }
    Repeater { model: 7
        Drift { x: w.width * (((index * 0.31) + 0.12) % 1); y: w.height * (((index * 0.43) + 0.15) % 1); moving: w.moving; dx: w.width * (0.1 + (index % 3) * 0.05); dy: w.height * (0.16 + (index % 2) * 0.1); time: 26000 + index * 4700; phase: index * 1.1
            Glow { size: w.height * (0.75 + (index % 3) * 0.28); x: -size / 2; y: -size / 2; tint: w.pal[1 + index % 4]; strength: 0.62 } } }
}
