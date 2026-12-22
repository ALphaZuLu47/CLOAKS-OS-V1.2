import QtQuick

Image {
    property string name: ""
    property int size: 24
    property bool onAccent: false     // drawn on an accent-coloured button
    source: name ? Theme.icon(name, onAccent) : ""
    sourceSize.width: size
    sourceSize.height: size
    width: size
    height: size
    smooth: true
}
