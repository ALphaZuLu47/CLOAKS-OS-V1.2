import QtQuick
import "../client"

Row {
    property int buttonSize: 48
    spacing: Theme.s2
    IconButton { width: parent.buttonSize; height: width; icon: "prev"; onClicked: Media.control("previous") }
    IconButton { width: parent.buttonSize; height: width; icon: Media.playing ? "pause" : "play"; filled: true; onClicked: Media.control("toggle") }
    IconButton { width: parent.buttonSize; height: width; icon: "next"; onClicked: Media.control("next") }
}
