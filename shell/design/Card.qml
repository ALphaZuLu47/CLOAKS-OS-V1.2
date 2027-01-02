import QtQuick

// A dark rounded surface. Tappable when `clickable` is set; long-press emits `held`.
Rectangle {
    id: card
    property bool clickable: false
    signal clicked()
    signal held()
    default property alias content: inner.data
    property int padding: Theme.s5
    property color base: Theme.cardColor
    property bool bare: false          // no edge, shadow or shine: just what's on it
    property var wash: null            // [top, bottom] colours behind the content (weather, media)
    color: area.pressed && clickable ? Theme.pressed : clickable && hov.hovered && Input.pointerMode ? Qt.lighter(base, 1.12) : base
    activeFocusOnTab: clickable && visible
    Keys.onReturnPressed: if (clickable) clicked()
    Keys.onEnterPressed: if (clickable) clicked()
    HoverHandler { id: hov; enabled: card.clickable }
    radius: Theme.radiusCard
    border.width: bare ? 0 : Theme.borderWidth
    border.color: Theme.borderColor
    Rectangle { visible: card.wash !== null; anchors.fill: parent; anchors.margins: card.border.width; radius: card.radius
                gradient: Gradient { GradientStop { position: 0; color: card.wash ? card.wash[0] : "transparent" }
                                     GradientStop { position: 1; color: card.wash ? card.wash[1] : "transparent" } } }
    // The newer look: light falls on the top of a card, and its edge catches it
    Rectangle { visible: !card.bare && Theme.vivid && !Theme.hardShadow && Theme.mode === "dark"; anchors.fill: parent; radius: card.radius; color: "transparent"
                border.width: card.border.width ? 0 : 1; border.color: Qt.rgba(1, 1, 1, 0.055)
                gradient: Gradient { GradientStop { position: 0; color: Qt.rgba(1, 1, 1, 0.05) } GradientStop { position: 0.55; color: Qt.rgba(1, 1, 1, 0) } } }
    // Shape language from the theme's style. Negative z draws beneath the card.
    Rectangle {   // brutalist offset shadow
        visible: Theme.hardShadow && !card.bare; z: -1; x: 6; y: 6; width: parent.width; height: parent.height
        radius: parent.radius; color: Theme.textPrimary
    }
    Repeater {    // soft shadow / neon glow: a few widening translucent rings
        model: card.bare ? 0 : Theme.glow > 0 ? 3 : Theme.softShadow ? 2 : 0
        Rectangle {
            z: -1; anchors.fill: parent; anchors.margins: -(index + 1) * 3; anchors.topMargin: Theme.softShadow ? -(index + 1) * 1 : anchors.margins
            radius: card.radius + (index + 1) * 3; color: "transparent"; border.width: 3
            border.color: Theme.glow > 0 ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, Theme.glow * (0.5 - index * 0.15))
                                         : Qt.rgba(0, 0, 0, 0.10 - index * 0.04)
        }
    }
    Item {        // HUD corner marks
        visible: Theme.corners; anchors.fill: parent; anchors.margins: 6; z: 2
        Rectangle { width: 14; height: 2; color: Theme.accent }
        Rectangle { width: 2; height: 14; color: Theme.accent }
        Rectangle { anchors.right: parent.right; anchors.bottom: parent.bottom; width: 14; height: 2; color: Theme.accent }
        Rectangle { anchors.right: parent.right; anchors.bottom: parent.bottom; width: 2; height: 14; color: Theme.accent }
    }
    Behavior on color { ColorAnimation { duration: Theme.quick } }
    // Declared before the content so controls inside the card stay tappable.
    MouseArea {
        id: area
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: card.clickable ? Qt.PointingHandCursor : Qt.ArrowCursor
        // With a mouse, right-click does what a long press does on a touchscreen
        onClicked: (m) => { if (m.button === Qt.RightButton) card.held(); else if (card.clickable) card.clicked() }
        onPressAndHold: (m) => { if (m.button === Qt.LeftButton) card.held() }
    }
    FocusRing { visible: card.activeFocus && Input.keyNav; z: 3 }
    Item {
        id: inner
        anchors.fill: parent
        anchors.margins: card.padding
    }
}
