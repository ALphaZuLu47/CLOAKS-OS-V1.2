import QtQuick

// A row of choices in one rounded bar. model: [[value, "Label"] or [value, "Label", "icon"]]
Rectangle {
    id: b
    property var model: []
    property string value: ""
    property int size: 44
    signal chosen(string value)
    implicitWidth: row.width + 8
    implicitHeight: size + 8
    radius: Theme.buttonShape === "square" ? Theme.radiusControl : height / 2
    color: Theme.tile
    Row {
        id: row
        x: 4; y: 4; spacing: 2
        Repeater {
            model: b.model
            Rectangle {
                readonly property bool on: b.value === modelData[0]
                width: inner.width + Theme.s4 * 2; height: b.size
                radius: Theme.buttonShape === "square" ? Theme.radiusControl : height / 2
                color: on ? Theme.accent : area.pressed || (hov.hovered && Input.pointerMode) ? Theme.pressed : "transparent"
                Behavior on color { ColorAnimation { duration: Theme.quick } }
                Row { id: inner; anchors.centerIn: parent; spacing: Theme.s2
                    Icon { visible: !!modelData[2]; name: modelData[2] || ""; size: 18; onAccent: parent.parent.on; anchors.verticalCenter: parent.verticalCenter }
                    CText { text: modelData[1]; visible: text !== ""; font.weight: Font.Medium; color: parent.parent.on ? Theme.textOnAccent : Theme.textPrimary; anchors.verticalCenter: parent.verticalCenter } }
                HoverHandler { id: hov }
                activeFocusOnTab: visible
                Keys.onReturnPressed: b.chosen(modelData[0]); Keys.onSpacePressed: b.chosen(modelData[0])
                FocusRing { visible: parent.activeFocus && Input.keyNav }
                MouseArea { id: area; anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: b.chosen(modelData[0]) }
            }
        }
    }
}
