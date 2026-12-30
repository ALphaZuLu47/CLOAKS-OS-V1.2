import QtQuick

Image {
    property string name: ""
    property int size: 24
    property bool onAccent: false     // drawn on an accent-coloured button
    property var on: null             // the colour it sits on, when it isn't the page or a card
    source: name ? Theme.icon(name, onAccent, on) : ""
    sourceSize.width: size
    sourceSize.height: size
    width: size
    height: size
    smooth: true
}
