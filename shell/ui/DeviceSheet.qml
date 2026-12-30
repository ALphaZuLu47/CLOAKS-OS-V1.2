import QtQuick
import "../design"
import "../client"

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

            // --- light: a tall slider, whites and colours ---
            Row { visible: !!s.caps.brightness && !!s.d && s.d.kind === "light"; anchors.horizontalCenter: parent.horizontalCenter; spacing: Theme.s7
                Pill { width: 112; height: 230; value: s.st.brightness || 0; on: !!s.st.power; color: s.d ? (Theme.restrained ? Theme.accent : HomeStore.lampColor(s.d)) : Theme.lamp
                       onTapped: s.send({ power: !s.st.power }); onReleased: (v) => s.send(v < 2 ? { power: false } : { brightness: v }) }
                Column { anchors.verticalCenter: parent.verticalCenter; spacing: Theme.s4; width: 330
                    CText { text: !s.st.power ? "Off" : (s.st.brightness || 0) + "%"; role: "hero"; font.weight: Font.Normal }
                    Column { visible: !!s.caps.color_temp; width: parent.width; spacing: Theme.s1
                        CText { text: "Warm to cool"; secondary: true }
                        Item { width: parent.width; height: 48
                            Rectangle { anchors.verticalCenter: parent.verticalCenter; width: parent.width; height: 20; radius: 10
                                gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: "#ffb35c" } GradientStop { position: 0.6; color: "#fff3e2" } GradientStop { position: 1; color: "#cfe0ff" } } }
                            CSlider { anchors.fill: parent; bare: true; from: s.caps.color_temp ? s.caps.color_temp.min : 2200; to: s.caps.color_temp ? s.caps.color_temp.max : 6500
                                      value: s.st.color_temp || 3000; onReleased: (v) => s.send({ color_temp: Math.round(v / 50) * 50 }) } } }
                    Swatches { visible: !!s.caps.color; columns: 6; dot: 44; whites: false; current: s.st.color || ""; onPicked: (c) => s.send(c) } } }
            Column { visible: !!s.caps.brightness && !!s.d && s.d.kind !== "light"; width: parent.width; spacing: Theme.s2
                CText { text: "Brightness  " + (s.st.brightness !== undefined ? s.st.brightness + "%" : ""); secondary: true }
                CSlider { width: parent.width; value: s.st.brightness || 0; onReleased: (v) => s.send({ brightness: v }) } }

            // --- climate ---
            Loader { active: !!s.d && s.d.kind === "thermostat"; visible: active; anchors.horizontalCenter: parent.horizontalCenter; width: 340; height: active ? 340 : 0
                     sourceComponent: Thermostat { device: s.d; color: "transparent" } }
            Row { visible: !!s.caps.mode; anchors.horizontalCenter: parent.horizontalCenter
                SegBar { value: s.st.mode || ""; model: (s.caps.mode ? s.caps.mode.options : []).map(function(m) { return [m, m.charAt(0).toUpperCase() + m.slice(1)] }); onChosen: (v) => s.send({ mode: v }) } }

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
                                        if (modelData === "temperature") return HomeStore.deg(v)
                                        return v + (s.caps[modelData].unit ? " " + s.caps[modelData].unit : "") } } } } } }

            // --- household settings ---
            Rectangle { width: parent.width; height: 1; color: Theme.divider; visible: Api.can("home:admin") }
            Column { visible: Api.can("home:admin"); width: parent.width; spacing: Theme.s3
                Row { spacing: Theme.s3; width: parent.width
                    Field { id: nameField; visible: s.renaming; width: parent.width - 240; text: s.d ? s.d.name : "" }
                    CButton { text: s.renaming ? "Save" : "Rename"; kind: s.renaming ? "primary" : "secondary"
                              onClicked: { if (s.renaming) HomeStore.edit(s.deviceId, { name: nameField.text }); s.renaming = !s.renaming } }
                    CButton { text: s.d && s.d.favorite ? "★ Favorite" : "☆ Add to favorites"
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
