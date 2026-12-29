pragma Singleton
import QtQuick

// How the person is using CLOAK right now: touch, mouse, keyboard, or a mix.
// Main.qml fills `keyboard`, `mouse` and `touchscreen` from cloakd (/system/input,
// re-read every few seconds so plugging in a keyboard or mouse is noticed), and sets
// `lastPointer` from whatever was actually used last: touching the screen switches to
// touch, moving the mouse switches to mouse, like a Windows 2-in-1 or an iPad.
QtObject {
    property bool keyboard: false
    property bool mouse: false
    property bool touchscreen: false
    property string lastPointer: "touch"         // "touch" | "mouse"
    property string oskSetting: "auto"           // Settings › Keyboard, mouse, touch
    property bool keyNav: false                  // Tab was used: show focus rings

    // Pointer, hover highlights and right-click: a mouse is plugged in and was used last
    // (or it's the only way to point)
    readonly property bool pointerMode: mouse && (lastPointer === "mouse" || !touchscreen)
    // The on-screen keyboard: when a finger was used last, or no real keyboard is connected
    readonly property bool onScreenKeyboard: oskSetting === "always" || (oskSetting === "auto" && (!keyboard || (touchscreen && lastPointer === "touch")))
}
