import QtQuick

// Whites and colours for a lamp. Emits {color_temp: K} or {color: "#rrggbb"}.
Grid {
    id: g
    property bool whites: true
    property bool colours: true
    property int dot: 34
    property string current: ""
    signal picked(var change)
    spacing: Theme.s2
    Repeater {
        model: (g.whites ? [["#FFC27A", { color_temp: 2700 }], ["#FFE6C4", { color_temp: 3500 }], ["#E9F1FF", { color_temp: 5500 }]] : [])
            .concat(g.colours ? [["#FF6A55", { color: "#ff4a30" }], ["#5AA9FF", { color: "#2f8cff" }], ["#5BE0B3", { color: "#2bd9a0" }], ["#B07BFF", { color: "#8a4dff" }], ["#FF7FC4", { color: "#ff4fa8" }], ["#FFD84D", { color: "#ffc400" }]] : [])
        Rectangle { width: g.dot; height: g.dot; radius: width / 2; color: modelData[0]
            border.width: g.current !== "" && g.current === modelData[1].color ? 3 : 0; border.color: Theme.textPrimary
            MouseArea { anchors.fill: parent; anchors.margins: -Theme.s1; cursorShape: Qt.PointingHandCursor; onClicked: g.picked(modelData[1]) } }
    }
}
