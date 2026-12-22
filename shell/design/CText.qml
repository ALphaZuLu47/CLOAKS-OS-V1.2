import QtQuick

// Text in CLOAK's type scale. Use role: "display" | "hero" | "title" | "heading" | "body" | "small"
Text {
    property string role: "body"
    property bool secondary: false
    property bool muted: false
    color: muted ? Theme.textMuted : secondary ? Theme.textSecondary : Theme.textPrimary
    font.family: Theme.fontFamily
    font.pixelSize: ({ display: Theme.sizeDisplay, hero: Theme.sizeHero, title: Theme.sizeTitle,
                       heading: Theme.sizeHeading, body: Theme.sizeBody, small: Theme.sizeSmall })[role]
    font.weight: role === "display" ? Theme.clockWeight : (role === "title" || role === "heading") ? Font.DemiBold : Font.Normal
    font.features: { "tnum": 1 }
    wrapMode: Text.NoWrap
    elide: Text.ElideRight
}
