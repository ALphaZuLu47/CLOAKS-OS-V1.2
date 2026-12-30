import QtQuick
import "../../design"

// For dashboard widgets whose feature is on the roadmap but not built yet.
WidgetFrame {
    property string feature: ""
    CText { text: "Coming in a later milestone"; secondary: true }
}
