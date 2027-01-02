import QtQuick
import "../design"
import "../client"

// Settings › Bluetooth: what's paired, and finding something new.
Flickable {
    id: p
    contentHeight: col.height + Theme.s6; clip: true; boundsBehavior: Flickable.StopAtBounds
    property var d: null
    property string busy: ""               // the address something is being done to
    property string problem: ""
    property bool asked: false
    readonly property bool mayChange: Api.can("system:basic")
    function load() { Api.get("/system/bluetooth", function(ok, r) { if (ok) p.d = r; else if (!p.d) p.problem = r.detail }) }
    function search() { asked = true; problem = ""; Api.post("/system/bluetooth/search", {}, function(ok, r) { if (!ok) p.problem = r.detail; p.load() }) }
    function act(what, address) { busy = address; problem = ""; Api.post("/system/bluetooth/" + what, { address: address }, function(ok, r) { p.busy = ""; if (ok) p.d = r; else { p.problem = r.detail; p.load() } }) }
    Component.onCompleted: load()
    Timer { interval: p.busy !== "" || (p.d && p.d.searching) ? 1000 : 4000; running: p.visible; repeat: true; onTriggered: p.load() }
    function icon(k) { return ({ speaker: "sound", keyboard: "keyboard", phone: "phone", computer: "desktop" })[k] === "phone" ? "bell" : ({ speaker: "sound", keyboard: "keyboard", computer: "desktop", camera: "camera" })[k] || "bluetooth" }
    function word(k) { return ({ speaker: "Speaker or headphones", keyboard: "Keyboard", mouse: "Mouse", controller: "Controller or remote", phone: "Phone", computer: "Computer", tablet: "Tablet", printer: "Printer", camera: "Camera" })[k] || "Bluetooth device" }
    function near(s) { return s === null || s === undefined ? "" : s > -60 ? "very close" : s > -75 ? "nearby" : "far away" }
    Column {
        id: col
        width: parent.width; spacing: Theme.s3
        CText { text: "Bluetooth"; role: "title"; font.weight: Font.Medium }
        CText { visible: !!p.d && !p.d.ready; width: parent.width; wrapMode: Text.WordWrap; color: Theme.warning; text: p.d ? p.d.reason : "" }
        CText { visible: !!p.d && p.d.paired.length > 0; text: "Your devices"; role: "heading" }
        Repeater { model: p.d ? p.d.paired : []
            ListRow { width: col.width; clickable: false; icon: p.icon(modelData.kind); title: modelData.name || modelData.address
                detail: [p.busy === modelData.address ? "One moment…" : modelData.connected ? "Connected" : "Not connected", modelData.battery !== null ? modelData.battery + "% battery" : "", p.word(modelData.kind)].filter(function(x) { return x }).join("  ·  ")
                Row { spacing: Theme.s2; visible: p.mayChange
                    CButton { text: modelData.connected ? "Disconnect" : "Connect"; kind: modelData.connected ? "secondary" : "primary"; busy: p.busy === modelData.address; enabled: p.busy === ""
                              onClicked: p.act(modelData.connected ? "disconnect" : "connect", modelData.address) }
                    CButton { text: "Forget"; kind: "quiet"; enabled: p.busy === ""; onClicked: p.act("forget", modelData.address) } } } }
        CText { text: "Add a device"; role: "heading" }
        CText { width: parent.width; wrapMode: Text.WordWrap; secondary: true
                text: "Put it in pairing mode first: usually hold its Bluetooth button until a light flashes. If it's connected to a phone, turn Bluetooth off on that phone for a moment." }
        CButton { kind: "primary"; text: p.d && p.d.searching ? "Searching…" : p.asked ? "Search again" : "Search"; enabled: p.mayChange && !!p.d && p.d.ready && !p.d.searching && p.busy === ""; onClicked: p.search() }
        CText { visible: text !== ""; width: parent.width; wrapMode: Text.WordWrap; font.weight: Font.Medium; color: p.problem || (p.d && p.d.detail) ? Theme.warning : Theme.textPrimary
                text: p.problem ? p.problem : p.d ? p.d.message : "" }
        Repeater { model: p.d ? p.d.nearby : []
            ListRow { width: col.width; icon: p.icon(modelData.kind); title: modelData.name; clickable: p.mayChange && p.busy === "" && !p.d.searching
                detail: p.busy === modelData.address ? p.d.message || "Pairing…" : p.word(modelData.kind) + (p.near(modelData.signal) ? ", " + p.near(modelData.signal) : "")
                onClicked: p.act("pair", modelData.address)
                CButton { text: p.busy === modelData.address ? "Pairing…" : "Pair"; kind: "primary"; busy: p.busy === modelData.address; enabled: p.mayChange && p.busy === "" && !p.d.searching; onClicked: p.act("pair", modelData.address) } } }
        CText { visible: p.asked && !!p.d && !p.d.searching && p.d.nearby.length === 0 && !p.problem && !p.d.message; text: "Nothing with a name was found. Is it in pairing mode?"; secondary: true }
        CText { visible: !!p.d && p.d.unnamed > 0 && p.asked; role: "small"; muted: true; width: parent.width; wrapMode: Text.WordWrap
                text: p.d ? p.d.unnamed + (p.d.unnamed === 1 ? " nearby gadget without a name isn't shown." : " nearby gadgets without a name aren't shown.") + " They're mostly phones, watches and trackers." : "" }
    }
}
