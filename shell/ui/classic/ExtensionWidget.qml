import QtQuick
import "../../design"
import "../../client"

// Hosts a widget from an AI-built extension. The extension gets the theme and a
// narrow API object, never the shell's token or its other objects.
WidgetFrame {
    id: f
    property string type: ""
    readonly property var info: Api.extWidget(type)
    title: info ? info.title : "Extension"
    icon: "assistant"

    QtObject {
        id: extApi
        // Paths an extension may never call, even though it runs as the signed-in user.
        readonly property var blocked: ["/auth", "/users", "/assistant/key", "/developer", "/system/network", "/system/session"]
        function allowed(path) {
            if (typeof path !== "string" || path.charAt(0) !== "/" || path.indexOf("..") >= 0) return false
            for (var i = 0; i < blocked.length; i++) if (path.indexOf(blocked[i]) === 0) return false
            return true
        }
        function guard(path, cb) { if (!allowed(path)) { if (cb) cb(false, { detail: "Not allowed for extensions" }); return false } return true }
        function get(path, cb) { if (guard(path, cb)) Api.get(path, cb) }
        function post(path, body, cb) { if (guard(path, cb)) Api.post(path, body, cb) }
        function put(path, body, cb) { if (guard(path, cb)) Api.put(path, body, cb) }
        function del(path, cb) { if (guard(path, cb)) Api.del(path, cb) }
    }

    // theme and api are passed at creation, so they exist before the extension's
    // Component.onCompleted runs. The URL includes the version folder, so an update
    // always loads fresh code.
    function reload() {
        if (f.info) loader.setSource(f.info.qml_url, { theme: Theme, api: extApi })
        else loader.source = ""
    }
    onInfoChanged: reload()
    Component.onCompleted: reload()
    Loader { id: loader; anchors.fill: parent }
    CText {
        anchors.fill: parent
        visible: !f.info || loader.status === Loader.Error
        wrapMode: Text.WordWrap; secondary: true
        text: !f.info ? "This extension is turned off or was removed." : "This widget couldn't load. Roll it back in Settings › Developer."
    }
}
