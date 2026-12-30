import QtQuick
import "../../design"
import "../../client"

// Every control a device offers, built from its capabilities, plus name, room and removal.
Sheet {
    id: s
    property string deviceId: ""
    readonly property var d: HomeStore.find(deviceId)
    readonly property var st: d ? d.state : ({})
    readonly property var caps: d ? d.caps : ({})
    property bool askPin: false
    property string pinError: ""
    property bool renaming: false
    function show(id) { deviceId = id; askPin = false; renaming = false; open() }
    function send(ch) { HomeStore.set(deviceId, ch) }
    sheetHeight: parent ? parent.height * 0.82 : 600

    Flickable {
        anchors.fill: parent; clip: true; contentHeight: col.height
        Column {
            id: col; width: parent.width; spacing: Theme.s5
            visible: !!s.d

            Row {
                width: parent.width; spacing: Theme.s4
                Rectangle { width: 56; height: 56; radius: Theme.radiusControl; color: s.d && HomeStore.isOn(s.d) ? Theme.accent : Theme.raised
                    Icon { anchors.centerIn: parent; name: s.d ? HomeStore.icon(s.d) : ""; size: 28; onAccent: !!s.d && HomeStore.isOn(s.d) } }
                Column { width: parent.width - 56 - Theme.s4 - 120; anchors.verticalCenter: parent.verticalCenter
                    CText { text: s.d ? s.d.name : ""; role: "title"; width: parent.width; elide: Text.ElideRight }
                    CText { text: s.d ? [s.d.manufacturer, s.d.model, s.d.protocol_label].filter(function(x) { return x }).join(" · ") : ""
                            role: "small"; secondary: true; width: parent.width; elide: Text.ElideRight } }
                Toggle { visible: !!(s.caps.power || s.caps.connected); anchors.verticalCenter: parent.verticalCenter
                         checked: !!(s.st.power || s.st.connected)
                         onToggled: (v) => s.send(s.caps.power ? { power: v } : { connected: v }) }
            }
            CText { visible: !!s.d && !s.d.available; text: "This device isn't responding. Check it has power and is within range."
                    color: Theme.warning; width: parent.width; wrapMode: Text.WordWrap }

            // --- light ---
            Column { visible: !!s.caps.brightness; width: parent.width; spacing: Theme.s2
                CText { text: "Brightness  " + (s.st.brightness !== undefined ? s.st.brightness + "%" : ""); secondary: true }
                CSlider { width: parent.width; value: s.st.brightness || 0; onReleased: (v) => s.send({ brightness: v }) } }
            Column { visible: !!s.caps.color_temp; width: parent.width; spacing: Theme.s2
                CText { text: "White  " + (s.st.color_temp ? s.st.color_temp + " K" : ""); secondary: true }
                Rectangle { width: parent.width; height: 10; radius: 5
                    gradient: Gradient { orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: "#ffb35c" } GradientStop { position: 1; color: "#dfeaff" } } }
                CSlider { width: parent.width; from: s.caps.color_temp ? s.caps.color_temp.min : 2200; to: s.caps.color_temp ? s.caps.color_temp.max : 6500
                          value: s.st.color_temp || 3000; onReleased: (v) => s.send({ color_temp: Math.round(v / 50) * 50 }) } }
            Column { visible: !!s.caps.color; width: parent.width; spacing: Theme.s2
                CText { text: "Colour"; secondary: true }
                Flow { width: parent.width; spacing: Theme.s3
                    Repeater { model: ["#ff2a1a", "#ff8a00", "#ffd400", "#2bd94a", "#14b8a6", "#00d5ff", "#1f5bff", "#8a2be2", "#ff00c8", "#ff5fa2", "#ffffff"]
                        Rectangle { width: 44; height: 44; radius: 22; color: modelData
                            border.width: s.st.color === modelData ? 3 : 1; border.color: s.st.color === modelData ? Theme.textPrimary : Theme.divider
                            MouseArea { anchors.fill: parent; anchors.margins: -4; onClicked: s.send({ color: modelData }) } } } } }

            // --- climate ---
            Row { visible: !!s.caps.target_temp; spacing: Theme.s5
                Column { anchors.verticalCenter: parent.verticalCenter
                    CText { text: s.st.temperature !== undefined ? s.st.temperature + "°" : "–"; role: "display"; font.pixelSize: 56 }
                    CText { text: "Now"; secondary: true } }
                IconButton { icon: "prev"; filled: true; anchors.verticalCenter: parent.verticalCenter
                             onClicked: s.send({ target_temp: (s.st.target_temp || 20) - 0.5 }) }
                Column { anchors.verticalCenter: parent.verticalCenter
                    CText { text: (s.st.target_temp !== undefined ? s.st.target_temp : "–") + "°"; role: "title"; font.pixelSize: 40; color: Theme.accent }
                    CText { text: "Target"; secondary: true } }
                IconButton { icon: "next"; filled: true; anchors.verticalCenter: parent.verticalCenter
                             onClicked: s.send({ target_temp: (s.st.target_temp || 20) + 0.5 }) } }
            Flow { visible: !!s.caps.mode; width: parent.width; spacing: Theme.s2
                Repeater { model: s.caps.mode ? s.caps.mode.options : []
                    CButton { text: modelData.charAt(0).toUpperCase() + modelData.slice(1); kind: s.st.mode === modelData ? "primary" : "secondary"
                              onClicked: s.send({ mode: modelData }) } } }

            // --- lock ---
            Column { visible: !!s.caps.lock; width: parent.width; spacing: Theme.s3
                CButton { width: parent.width; kind: "primary"; icon: s.st.lock === "locked" ? "unlock" : "lock"
                          text: s.st.lock === "locked" ? "Unlock" : "Lock"
                          onClicked: s.st.lock === "locked" ? (s.askPin = true, s.pinError = "") : s.send({ lock: "locked" }) }
                CText { visible: s.askPin; text: "Enter your PIN to unlock " + (s.d ? s.d.name : ""); anchors.horizontalCenter: parent.horizontalCenter }
                PinPad { id: pad; visible: s.askPin; anchors.horizontalCenter: parent.horizontalCenter; error: s.pinError
                    onSubmitted: (pin) => HomeStore.set(s.deviceId, { lock: "unlocked" }, pin, function(ok, detail) {
                        pad.reset(); if (ok) s.askPin = false; else s.pinError = detail }) } }

            // --- blinds, fans ---
            Column { visible: !!s.caps.position; width: parent.width; spacing: Theme.s2
                CText { text: "Open  " + (s.st.position !== undefined ? s.st.position + "%" : ""); secondary: true }
                CSlider { width: parent.width; value: s.st.position || 0; onReleased: (v) => s.send({ position: v }) } }
            Row { visible: !!s.caps.cover; spacing: Theme.s3
                CButton { text: "Open"; onClicked: s.send({ cover: "open" }) }
                CButton { text: "Stop"; onClicked: s.send({ cover: "stop" }) }
                CButton { text: "Close"; onClicked: s.send({ cover: "close" }) } }
            Column { visible: !!s.caps.fan_speed; width: parent.width; spacing: Theme.s2
                CText { text: "Speed  " + (s.st.fan_speed !== undefined ? s.st.fan_speed + "%" : ""); secondary: true }
                CSlider { width: parent.width; value: s.st.fan_speed || 0; onReleased: (v) => s.send({ fan_speed: v }) } }

            // --- readings ---
            Flow { width: parent.width; spacing: Theme.s3
                Repeater {
                    model: ["temperature", "humidity", "illuminance", "co2", "power_w", "energy_kwh", "battery", "motion", "contact", "leak", "smoke", "button"]
                        .filter(function(k) { return s.caps[k] && !s.caps[k].writable && !(k === "temperature" && s.caps.target_temp) })
                    Card { width: 150; height: 84; padding: Theme.s3
                        Column {
                            CText { text: s.caps[modelData].label; role: "small"; secondary: true }
                            CText { role: "title"
                                text: { var v = s.st[modelData]; if (v === undefined) return "–"
                                        if (typeof v === "boolean") return modelData === "contact" ? (v ? "Open" : "Closed") : (v ? "Yes" : "No")
                                        return v + (s.caps[modelData].unit ? " " + s.caps[modelData].unit : "") } } } } } }

            // --- household settings ---
            Rectangle { width: parent.width; height: 1; color: Theme.divider; visible: Api.can("home:admin") }
            Column { visible: Api.can("home:admin"); width: parent.width; spacing: Theme.s3
                Row { spacing: Theme.s3; width: parent.width
                    Field { id: nameField; visible: s.renaming; width: parent.width - 240; text: s.d ? s.d.name : "" }
                    CButton { text: s.renaming ? "Save" : "Rename"; kind: s.renaming ? "primary" : "secondary"
                              onClicked: { if (s.renaming) HomeStore.edit(s.deviceId, { name: nameField.text }); s.renaming = !s.renaming } }
                    CButton { text: s.d && s.d.favorite ? "★ Favourite" : "☆ Add to favourites"
                              onClicked: HomeStore.edit(s.deviceId, { favorite: !(s.d && s.d.favorite) }) } }
                CText { text: "Room"; secondary: true }
                Flow { width: parent.width; spacing: Theme.s2
                    Repeater { model: HomeStore.rooms
                        CButton { text: modelData.name; kind: s.d && s.d.room_id === modelData.id ? "primary" : "quiet"
                                  onClicked: HomeStore.edit(s.deviceId, { room_id: modelData.id }) } } }
                CButton { text: "Remove from CLOAK"; kind: "quiet"; icon: "trash"
                          onClicked: Api.del("/home/devices/" + encodeURIComponent(s.deviceId), function() { HomeStore.reload(); s.close() }) } }
            Item { width: 1; height: Theme.s6 }
        }
    }
}
