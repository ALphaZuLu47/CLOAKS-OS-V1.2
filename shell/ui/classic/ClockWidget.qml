import QtQuick
import "../../design"
import "../../client"

WidgetFrame {
    id: w
    property date now: new Date()
    Timer { interval: 1000; running: true; repeat: true; onTriggered: w.now = new Date() }
    function greeting() {
        var h = now.getHours()
        var part = h < 5 ? "Good night" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"
        return Api.me ? part + ", " + Api.me.name : part
    }
    Row {
        id: line
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width
        spacing: Theme.s6
        Row {
            id: timeRow
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.s2
            CText { id: big; role: "display"
                    text: Api.clock24() ? Qt.formatTime(w.now, "HH:mm") : Qt.formatTime(w.now, "h:mm AP").split(" ")[0] }
            CText { visible: !Api.clock24(); text: Qt.formatTime(w.now, "AP"); role: "heading"; secondary: true
                    anchors.baseline: big.baseline }
        }
        Column {
            anchors.verticalCenter: parent.verticalCenter
            width: line.width - timeRow.width - line.spacing
            spacing: Theme.s1
            // narrow (portrait) screens get the short date rather than a cut-off one
            CText { width: parent.width; elide: Text.ElideRight; role: "title"; font.weight: Font.Normal
                    text: Qt.formatDate(w.now, "dddd d MMMM"); visible: implicitWidth <= parent.width; id: longDate }
            CText { width: parent.width; elide: Text.ElideRight; role: "title"; font.weight: Font.Normal
                    text: Qt.formatDate(w.now, "ddd d MMM"); visible: !longDate.visible }
            CText { width: parent.width; elide: Text.ElideRight; text: w.greeting(); secondary: true }
        }
    }
}
