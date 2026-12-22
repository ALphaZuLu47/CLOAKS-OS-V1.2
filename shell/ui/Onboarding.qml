import QtQuick
import "../design"
import "../client"

// First-run setup: welcome, network, owner account, PIN, weather location.
Item {
    id: ob
    signal finished()
    property int step: 0
    property string name: ""
    property string firstPin: ""
    property var networks: null
    property string netReason: ""
    property bool busy: false

    function next() { step += 1 }

    Rectangle { anchors.fill: parent; color: Theme.background }

    // progress dots
    Row {
        anchors.horizontalCenter: parent.horizontalCenter
        y: Theme.s6
        spacing: Theme.s2
        Repeater { model: 5
            Rectangle { width: index === ob.step ? 24 : 8; height: 8; radius: 4
                        color: index <= ob.step ? Theme.accent : Theme.divider
                        Behavior on width { NumberAnimation { duration: Theme.quick } } } }
    }

    // 0 — welcome
    Column {
        visible: ob.step === 0
        anchors.centerIn: parent
        spacing: Theme.s5
        Image { source: "../brand/cloak-mark.svg"; sourceSize: Qt.size(300, 302); width: 150; height: 151
                smooth: true; anchors.horizontalCenter: parent.horizontalCenter }
        CText { text: "CLOAK OS"; role: "hero"; font.letterSpacing: 18; font.weight: Font.Medium; anchors.horizontalCenter: parent.horizontalCenter }
        Rectangle { width: 360; height: 2; radius: 1; anchors.horizontalCenter: parent.horizontalCenter
                    gradient: Gradient { orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: "transparent" } GradientStop { position: 0.5; color: "#FFFFFF" } GradientStop { position: 1; color: "transparent" } } }
        CText { text: "Intelligence, in plain sight."; secondary: true; anchors.horizontalCenter: parent.horizontalCenter }
        Item { width: 1; height: Theme.s5 }
        CButton { text: "Get started"; kind: "primary"; width: 280; anchors.horizontalCenter: parent.horizontalCenter
                  onClicked: { ob.next(); ob.scan() } }
    }

    // 1 — network
    function scan() {
        Api.get("/system/network/wifi", function(ok, d) {
            if (!ok) { ob.netReason = d.detail; return }
            if (!d.available) { ob.netReason = d.reason; ob.networks = []; return }
            ob.networks = d.value || []
        })
    }
    Column {
        visible: ob.step === 1
        width: 640
        anchors.horizontalCenter: parent.horizontalCenter
        y: 120
        spacing: Theme.s4
        CText { text: "Connect to the internet"; role: "title" }
        CText { text: "CLOAK works without internet, but weather, the assistant and updates need it."
                secondary: true; wrapMode: Text.WordWrap; width: parent.width }
        CText { visible: ob.netReason !== ""; text: ob.netReason + ". Ethernet connects automatically."
                muted: true; wrapMode: Text.WordWrap; width: parent.width }
        ListView {
            id: nets
            width: parent.width; height: 300; clip: true
            model: ob.networks || []
            delegate: ListRow {
                width: nets.width
                icon: "wifi"
                title: modelData.ssid
                detail: modelData.connected ? "Connected" : (modelData.secure ? "Secured" : "Open") + " · " + modelData.signal + "%"
                onClicked: { wifiSheet.ssid = modelData.ssid; wifiSheet.secure = modelData.secure; wifiSheet.open() }
            }
        }
        Row { spacing: Theme.s3
            CButton { text: "Scan again"; onClicked: ob.scan() }
            CButton { text: "Continue"; kind: "primary"; onClicked: ob.next() } }
    }
    Sheet {
        id: wifiSheet
        property string ssid: ""
        property bool secure: true
        sheetHeight: 360
        Column {
            anchors.fill: parent; spacing: Theme.s4
            CText { text: "Join " + wifiSheet.ssid; role: "heading" }
            Field { id: wpass; width: parent.width; visible: wifiSheet.secure; placeholderText: "Password"
                    echoMode: TextInput.Password }
            CText { id: wifiErr; color: Theme.critical; role: "small"; text: "" }
            CButton { text: "Join"; kind: "primary"; busy: ob.busy
                onClicked: { ob.busy = true; wifiErr.text = ""
                    Api.post("/system/network/wifi", { ssid: wifiSheet.ssid, password: wpass.text || null }, function(ok, d) {
                        ob.busy = false
                        if (ok) { wifiSheet.close(); wpass.text = ""; ob.scan() } else wifiErr.text = d.detail })
                } }
        }
    }

    // 2 — your name
    Column {
        visible: ob.step === 2
        width: 560; anchors.horizontalCenter: parent.horizontalCenter; y: 160
        spacing: Theme.s4
        CText { text: "What should CLOAK call you?"; role: "title" }
        CText { text: "You'll be the owner of this CLOAK and can add the rest of the household later."
                secondary: true; wrapMode: Text.WordWrap; width: parent.width }
        Field { id: nameField; width: parent.width; placeholderText: "Your name"; maximumLength: 40 }
        CButton { text: "Continue"; kind: "primary"; enabled: nameField.text.trim().length > 0
                  onClicked: { ob.name = nameField.text.trim(); ob.next() } }
    }

    // 3 — PIN (entered twice)
    Column {
        visible: ob.step === 3
        anchors.horizontalCenter: parent.horizontalCenter; y: 110
        spacing: Theme.s4
        CText { text: ob.firstPin === "" ? "Choose a PIN" : "Enter it again"; role: "title"
                anchors.horizontalCenter: parent.horizontalCenter }
        CText { text: "4 to 8 digits. It protects settings and your account."; secondary: true
                anchors.horizontalCenter: parent.horizontalCenter }
        PinPad {
            id: pinPad
            onSubmitted: (pin) => {
                if (ob.firstPin === "") { ob.firstPin = pin; reset(); return }
                if (pin !== ob.firstPin) { error = "Those PINs didn't match. Try again."; ob.firstPin = ""; reset(); return }
                Api.post("/auth/setup", { name: ob.name, pin: pin }, function(ok, d) {
                    if (!ok) { pinPad.error = d.detail; ob.firstPin = ""; pinPad.reset(); return }
                    Api.setToken(d.token)
                    Api.loadMe(function() { ob.next() })
                })
            }
        }
    }

    // 4 — weather location
    property var places: []
    Column {
        visible: ob.step === 4
        width: 640; anchors.horizontalCenter: parent.horizontalCenter; y: 120
        spacing: Theme.s4
        CText { text: "Where's home?"; role: "title" }
        CText { text: "Used only for the weather forecast. You can change it in Settings."
                secondary: true; width: parent.width; wrapMode: Text.WordWrap }
        Row { spacing: Theme.s3; width: parent.width
            Field { id: placeField; width: parent.width - searchBtn.width - Theme.s3; placeholderText: "Town or city"
                    onAccepted: searchBtn.clicked() }
            CButton { id: searchBtn; text: "Search"
                onClicked: Api.get("/weather/places?q=" + encodeURIComponent(placeField.text), function(ok, d) {
                    if (ok) { ob.places = d; placeErr.text = d.length ? "" : "No places found." }
                    else placeErr.text = d.detail }) } }
        CText { id: placeErr; role: "small"; color: Theme.critical; text: "" }
        Repeater {
            model: ob.places
            ListRow { width: 640; icon: "location"; title: modelData.name; detail: modelData.region
                onClicked: Api.setSetting("weather.location", { name: modelData.name, latitude: modelData.latitude,
                                                               longitude: modelData.longitude }, function() { ob.finished() }) }
        }
        CButton { text: "Skip for now"; kind: "quiet"; onClicked: ob.finished() }
    }
}
