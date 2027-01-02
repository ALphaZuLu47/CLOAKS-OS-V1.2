import QtQuick
import "../design"
import "../client"

// Settings › Sound: volume, which speaker plays, which microphone listens, and a test for each.
Flickable {
    id: p
    signal saved(string key, var value)
    contentHeight: col.height + Theme.s6; clip: true; boundsBehavior: Flickable.StopAtBounds
    property var d: null
    property string testing: ""
    property var result: ({})              // node -> what the test said
    function load() { Api.get("/system/sound", function(ok, r) { if (ok) p.d = r }) }
    function use(kind, node) { Api.put("/system/sound", { kind: kind, node: node }, function(ok, r) { if (ok) p.d = r; else p.note(node, r.detail) }) }
    function note(node, text) { var r = Object.assign({}, result); r[node] = text; result = r }
    function test(kind, node) {
        testing = node; note(node, kind === "input" ? "Listening: say something…" : "Playing two notes…")
        Api.post("/system/sound/test", { kind: kind, node: node }, function(ok, r) { p.testing = ""
            p.note(node, !ok ? r.detail : !r.ok ? r.reason || "That didn't work" : kind === "output" ? "Did you hear it?" : r.level < 15 ? "It works, but it heard almost nothing. Is it muted?" : r.level < 45 ? "It works. It heard you quietly" : "It works. It heard you well") })
    }
    Component.onCompleted: load()
    Timer { interval: 3000; running: p.visible; repeat: true; onTriggered: p.load() }
    component Device: ListRow {
        property string kind
        width: col.width; icon: modelData.via === "bluetooth" ? "bluetooth" : kind === "input" ? "mic" : "sound"; title: modelData.name; selected: modelData.current
        detail: p.result[modelData.node] || (modelData.current ? "In use" : "Tap to use") + "  ·  " + ({ bluetooth: "Bluetooth", usb: "USB", hdmi: "Through the screen cable", "built-in": "Built in" })[modelData.via]
        onClicked: if (!modelData.current) p.use(kind, modelData.node)
        CButton { text: "Test"; busy: p.testing === modelData.node; enabled: p.testing === ""; onClicked: p.test(kind, modelData.node) }
    }
    Column {
        id: col
        width: parent.width; spacing: Theme.s3
        CText { text: "Sound"; role: "title"; font.weight: Font.Medium }
        Item { width: parent.width; height: 56
            CText { text: "Volume"; anchors.verticalCenter: parent.verticalCenter }
            CSlider { width: Math.min(420, parent.width * 0.6); anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; value: Api.settings["audio.volume"] !== undefined ? Api.settings["audio.volume"] : 50; onReleased: (v) => p.saved("audio.volume", v) } }
        CText { text: "Play sound through"; role: "heading" }
        Repeater { model: p.d ? p.d.output : []; Device { kind: "output" } }
        CText { visible: !!p.d && p.d.output.length === 0; width: parent.width; wrapMode: Text.WordWrap; secondary: true; text: p.d && !p.d.available ? "The sound system isn't running on this device." : "No speaker found. Pair one in Bluetooth, or plug one in." }
        CText { text: "Listen with"; role: "heading" }
        Repeater { model: p.d ? p.d.input : []; Device { kind: "input" } }
        CText { visible: !!p.d && p.d.available && p.d.input.length === 0; text: "No microphone found. Plug in a USB microphone and it appears here."; secondary: true }
    }
}
