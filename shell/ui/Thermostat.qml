import QtQuick
import "../design"
import "../client"

// A thermostat: turn the ring or tap the arrows
Rectangle {
    id: t
    property var device
    signal details()
    readonly property var s: device.state
    readonly property bool off: s.mode === "off" || s.target_temp === undefined
    readonly property color tone: Theme.restrained ? Theme.accent : s.mode === "cool" ? "#6FA8FF" : s.mode === "auto" ? Theme.good : "#FF9A5C"
    readonly property real target: HomeStore.toShown(s.target_temp === undefined ? 20 : s.target_temp)
    readonly property real step: HomeStore.imperial ? 1 : 0.5
    function to(v) { HomeStore.set(device.id, { target_temp: HomeStore.fromShown(v) }) }
    radius: Theme.radiusTile; color: Theme.tile; opacity: device.available ? 1 : 0.5
    border.width: Theme.borderWidth; border.color: Theme.borderColor
    CText { x: Theme.s4; y: Theme.s3; text: t.device.name; font.weight: Font.DemiBold; width: parent.width - 60 }
    IconButton { anchors.right: parent.right; width: 44; height: 44; icon: "forward"; opacity: 0.6; onClicked: t.details() }
    Dial {
        id: dial
        readonly property real side: Math.min(t.width - 32, t.height - 56)
        width: side; height: side; anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; anchors.bottomMargin: 6
        from: HomeStore.toShown(10); to: HomeStore.toShown(32); step: t.step; value: t.target; live: !t.off && t.device.available; color: t.tone
        now: t.s.temperature === undefined ? NaN : HomeStore.toShown(t.s.temperature)
        onReleased: (v) => t.to(v)
        Connections { target: t; function onTargetChanged() { dial.value = t.target } }
        Column { anchors.centerIn: parent; anchors.verticalCenterOffset: -6; spacing: -2
            CText { anchors.horizontalCenter: parent.horizontalCenter; text: t.off ? "Off" : dial.value + "°"; font.pixelSize: Math.round(dial.side * 0.24); font.weight: Theme.clockWeight === Font.Bold ? Font.Bold : Font.Normal }
            CText { anchors.horizontalCenter: parent.horizontalCenter; text: t.s.temperature !== undefined ? "Now " + HomeStore.deg(t.s.temperature) : ""; secondary: true; font.pixelSize: Theme.sizeSmall + 1 }
            CText { anchors.horizontalCenter: parent.horizontalCenter; visible: !t.off && dial.side > 170; text: ({ heat: "Heating", cool: "Cooling", auto: "Auto" })[t.s.mode] || ""; color: t.tone; font.pixelSize: Theme.sizeSmall + 1; font.weight: Font.DemiBold; topPadding: 4 } }
    }
    Row { anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; anchors.bottomMargin: 8; spacing: 6; visible: !t.off && dial.side > 130
        Repeater { model: [-1, 1]
            Rectangle { width: 44; height: 40; radius: Theme.buttonShape === "square" ? 4 : 20; color: Theme.mix(Theme.tile, Theme.textPrimary, ta.pressed ? 0.2 : 0.09)
                Icon { anchors.centerIn: parent; name: "back"; rotation: modelData < 0 ? -90 : 90; size: 20 }
                MouseArea { id: ta; anchors.fill: parent; onClicked: t.to(t.target + modelData * t.step) } } } }
}
