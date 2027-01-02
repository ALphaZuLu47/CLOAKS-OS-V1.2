import QtQuick
import "../design"
import "../client"

// Adding devices: devices found on their own, then one way per kind of device.
Sheet {
    id: s
    property string mode: ""           // "" (choose) | matter | zigbee | zwave | bluetooth | wifi
    property var nearby: []
    property bool busy: false
    property string message: ""
    function show() { mode = ""; message = ""; HomeStore.loadDiscovered(); open() }
    sheetHeight: parent ? parent.height * 0.82 : 600
    readonly property var latest: s.mode ? HomeStore.pairing[s.mode] : null

    Flickable {
        anchors.fill: parent; clip: true; contentHeight: col.height
        Column {
            id: col; width: parent.width; spacing: Theme.s4
            Row { spacing: Theme.s3
                IconButton { visible: s.mode !== ""; icon: "back"; onClicked: { s.mode = ""; s.message = "" } }
                CText { role: "title"; anchors.verticalCenter: parent.verticalCenter
                        text: ({ "": "Add a device", matter: "Matter", zigbee: "Zigbee", zwave: "Z-Wave", bluetooth: "Bluetooth", wifi: "Wi-Fi device" })[s.mode] } }

            // ---------- choose ----------
            Column { visible: s.mode === ""; width: parent.width; spacing: Theme.s3
                CText { visible: HomeStore.discovered.length > 0; text: "Found nearby"; secondary: true }
                Repeater { model: HomeStore.discovered
                    ListRow { width: col.width; icon: modelData.addable ? "plus" : "info"; clickable: false
                        title: modelData.name + (modelData.model ? "  ·  " + modelData.model : "")
                        detail: (modelData.features.length ? modelData.features.join(", ") + ". " : "") + modelData.note
                        CButton { visible: modelData.addable; text: "Add"; kind: "primary"
                                  onClicked: Api.post("/home/discovered/" + encodeURIComponent(modelData.id) + "/add", {}, function(ok, d) {
                                      if (ok) { HomeStore.reload(); HomeStore.loadDiscovered() } else s.message = d.detail }) } } }
                CText { text: "What kind of device is it? Check the box or the app it came with."; secondary: true; width: parent.width; wrapMode: Text.WordWrap }
                Grid { columns: 2; spacing: Theme.s3; width: parent.width
                    Repeater {
                        model: [["matter", "Matter", "Has a Matter logo and a setup code. Works with any brand.", "scene"],
                                ["zigbee", "Zigbee", "Hue, IKEA, Aqara, Sonoff and most battery sensors. Needs a USB Zigbee adapter.", "radio"],
                                ["zwave", "Z-Wave", "Locks, switches and sensors marked Z-Wave. Needs a USB Z-Wave stick.", "radio"],
                                ["bluetooth", "Bluetooth", "Headphones, speakers, keyboards and BTHome sensors.", "bluetooth"],
                                ["wifi", "Wi-Fi", "Shelly and WLED devices on your network.", "wifi"]]
                        Card { width: (col.width - Theme.s3) / 2; height: 128; clickable: true; padding: Theme.s4
                            onClicked: { s.mode = modelData[0]; s.message = ""; s.nearby = [] }
                            readonly property var proto: HomeStore.protocol(modelData[0])
                            Column { width: parent.width; spacing: Theme.s1
                                Row { spacing: Theme.s2
                                    Icon { name: modelData[3]; size: 22 }
                                    CText { text: modelData[1]; role: "heading" }
                                    Rectangle { width: 8; height: 8; radius: 4; anchors.verticalCenter: parent.verticalCenter
                                                color: proto && proto.state === "connected" ? Theme.good : Theme.textMuted } }
                                CText { text: modelData[2]; role: "small"; secondary: true; width: parent.width; wrapMode: Text.WordWrap; maximumLineCount: 3 } } } } } }

            // ---------- radio not running ----------
            readonly property var proto: s.mode ? HomeStore.protocol(s.mode) : null
            CText { visible: s.mode !== "" && !!col.proto && col.proto.state !== "connected"
                    text: col.proto ? col.proto.detail || (col.proto.label + " isn't running.") : ""
                    color: Theme.warning; width: parent.width; wrapMode: Text.WordWrap }

            // ---------- Matter ----------
            Column { visible: s.mode === "matter"; width: parent.width; spacing: Theme.s3
                CText { width: parent.width; wrapMode: Text.WordWrap
                        text: "Type the 11-digit code printed under the Matter QR code on the device or its box. Already using it with Apple Home, Google Home or Alexa? In that app choose \"Turn on pairing mode\" (or \"Share with other services\") to get a fresh code." }
                Field { id: code; width: parent.width; placeholderText: "1234-567-8901"; inputMethodHints: Qt.ImhPreferNumbers }
                CButton { text: s.busy ? "Adding…" : "Add device"; kind: "primary"; busy: s.busy
                    onClicked: { s.busy = true; s.message = ""
                        HomeStore.pair("matter", { code: code.text }, function(ok, d) { s.busy = false
                            s.message = ok ? "Added. Give it a name and a room in Home." : d.detail; if (ok) code.text = "" }) } }
                CText { visible: !!(HomeStore.protocol("matter") && !HomeStore.protocol("matter").thread_ready); width: parent.width; wrapMode: Text.WordWrap
                        role: "small"; secondary: true
                        text: "Thread devices (many sensors and plugs) need a Thread border router on your network: an Apple TV or HomePod mini, a Google Nest Hub, an Echo 4th gen or a Thread USB dongle. Adding them through Apple Home or Google Home first, then sharing them to CLOAK, always works." } }

            // ---------- Zigbee / Z-Wave ----------
            Column { visible: s.mode === "zigbee" || s.mode === "zwave"; width: parent.width; spacing: Theme.s3
                CText { width: parent.width; wrapMode: Text.WordWrap
                        text: s.mode === "zigbee" ? "CLOAK will listen for new Zigbee devices for 3 minutes. Then reset the device: most bulbs pair after being switched off and on 5 times; sensors and buttons have a small button to hold for 5 seconds."
                                                  : "CLOAK will listen for new Z-Wave devices for 1 minute. Then press the device's Z-Wave button, usually 3 times quickly." }
                Row { spacing: Theme.s3
                    CButton { text: "Start listening"; kind: "primary"
                              onClicked: HomeStore.pair(s.mode, s.mode === "zigbee" ? { seconds: 180 } : {}, function(ok, d) { if (ok) s.message = "Listening…" }) }
                    CButton { text: "Stop"; kind: "quiet"; onClicked: HomeStore.pair(s.mode, s.mode === "zigbee" ? { seconds: 0 } : { stop: true }) } }
                CText { visible: !!s.latest; text: s.latest ? s.latest.message : ""; role: "heading"; width: parent.width; wrapMode: Text.WordWrap }
                Row { visible: !!(s.latest && s.latest.needs === "pin"); spacing: Theme.s3
                    Field { id: dsk; width: 200; placeholderText: "5 digits"; inputMethodHints: Qt.ImhDigitsOnly; maximumLength: 5 }
                    CButton { text: "Confirm"; kind: "primary"; onClicked: HomeStore.pair("zwave", { pin: dsk.text }) } } }

            // ---------- Bluetooth ----------
            Column { visible: s.mode === "bluetooth"; width: parent.width; spacing: Theme.s3
                CText { width: parent.width; wrapMode: Text.WordWrap
                        text: "Put the device in pairing mode (usually hold its power or Bluetooth button until a light flashes), then search. Bluetooth sensors that broadcast readings appear under \"Found nearby\" on their own." }
                CButton { text: s.busy ? "Searching…" : "Search"; kind: "primary"; busy: s.busy
                    onClicked: { s.busy = true; s.nearby = []
                        HomeStore.pair("bluetooth", { scan: true, seconds: 16 }, function(ok, d) { s.busy = false; if (ok) s.nearby = d.nearby
                            s.message = ok && !d.nearby.length ? "Nothing found. Is it in pairing mode?" : "" }) } }
                Repeater { model: s.nearby
                    ListRow { width: col.width; icon: "bluetooth"; title: modelData.name; detail: modelData.sound ? "Speaker or headphones" : modelData.kind === "other" ? "Bluetooth device" : modelData.kind.charAt(0).toUpperCase() + modelData.kind.slice(1)
                        onClicked: { s.message = "Pairing with " + modelData.name + "…"
                            HomeStore.pair("bluetooth", { address: modelData.address }, function(ok, d) { s.message = ok ? "Paired and connected." : d.detail }) } } } }

            // ---------- Wi-Fi ----------
            Column { visible: s.mode === "wifi"; width: parent.width; spacing: Theme.s3
                CText { width: parent.width; wrapMode: Text.WordWrap
                        text: "Shelly and WLED devices on your Wi-Fi appear under \"Found nearby\" on their own. If one doesn't, type its address (shown in its own app or your router)." }
                Field { id: host; width: parent.width; placeholderText: "192.168.1.40" }
                CButton { text: "Add"; kind: "primary"
                          onClicked: HomeStore.pair("wifi", { host: host.text }, function(ok, d) { s.message = ok ? "Added." : d.detail }) } }

            CText { visible: s.message !== ""; text: s.message; width: parent.width; wrapMode: Text.WordWrap; color: Theme.accent }
            Item { width: 1; height: Theme.s6 }
        }
    }
}
