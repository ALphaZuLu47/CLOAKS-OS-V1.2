import QtQuick
import "../../design"

// CLOAK OS: the mark, big, in brushed silver on charcoal. "theme" takes the theme's own colours.
Item {
    id: w
    property bool moving: true
    property string variant: ""
    readonly property bool themed: variant === "theme"
    readonly property bool light: themed && Theme.mode === "light"
    readonly property color base: themed ? Theme.background : "#0A0A0C"
    readonly property color ink: themed ? Theme.accent : "#D9DADF"
    Rectangle { anchors.fill: parent; gradient: Gradient { GradientStop { position: 0; color: Qt.lighter(w.base, w.light ? 1.0 : 1.9) } GradientStop { position: 1; color: w.base } } }
    Drift { anchors.centerIn: parent; moving: w.moving; dx: 90; dy: 40; time: 36000; Glow { size: w.height * 1.7; x: -size / 2; y: -size / 2; tint: w.ink; strength: w.light ? 0.35 : 0.2 } }
    Image {
        id: mark
        anchors.horizontalCenter: parent.horizontalCenter; y: parent.height * 0.16; width: parent.height * 0.5; height: width; sourceSize: Qt.size(width * 1.5, width * 1.5)
        source: w.themed ? "data:image/svg+xml;utf8," + encodeURIComponent(w.svg) : "../../brand/cloak-mark.svg"
    }
    // The theme's version of brand/cloak-mark.svg
    readonly property string svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-25 0 656 660"><defs><linearGradient id="s" x1="0" y1="0" x2="1" y2="0.35"><stop offset="0" stop-color="' + Qt.darker(ink, 1.5)
        + '"/><stop offset="0.45" stop-color="' + Qt.lighter(ink, light ? 1.05 : 1.2) + '"/><stop offset="1" stop-color="' + Qt.darker(ink, 1.6) + '"/></linearGradient></defs><path fill="url(#s)" d="M303 5 C410 55 530 225 598 440 C626 500 566 600 375 653 C450 575 535 495 538 440 C524 300 416 170 303 140 C190 170 82 300 68 440 C71 495 156 575 231 653 C40 600 -20 500 8 440 C76 225 196 55 303 5 Z"/><path fill="#000" fill-opacity=".1" d="M303 5 C196 55 76 225 8 440 C1 470 116 575 231 653 C156 575 71 495 68 440 C82 300 190 170 303 140 Z"/></svg>'
    CText { anchors.horizontalCenter: parent.horizontalCenter; anchors.horizontalCenterOffset: font.letterSpacing / 2; y: parent.height * 0.7; text: "CLOAK OS"; color: w.ink; font.pixelSize: parent.height * 0.066; font.weight: Font.Light; font.letterSpacing: parent.height * 0.034; font.family: w.themed ? Theme.fontFamily : "Inter" }
    // A slow gleam passes over the silver
    Item { x: mark.x; y: mark.y; width: mark.width; height: mark.height; visible: w.moving
        Glow { id: gleam; size: mark.width * 0.5; tint: "#FFFFFF"; strength: 0.16; y: mark.height * 0.2
            SequentialAnimation on x { running: w.moving; loops: Animation.Infinite; NumberAnimation { from: -mark.width * 0.5; to: mark.width; duration: 7000; easing.type: Easing.InOutSine } PauseAnimation { duration: 6000 } } } }
}
