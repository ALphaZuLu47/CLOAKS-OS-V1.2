# ADR 0003: CLOAK HOME under cage, CLOAK DESKTOP under labwc

**Decision.** CLOAK HOME runs the QML shell full screen under `cage`, a single-app kiosk
Wayland compositor. CLOAK DESKTOP runs `labwc` with a CLOAK-styled `waybar` taskbar.
A small loop (`cloak-session`) starts whichever mode `/run/cloak/session/mode` names.
Launching a desktop app from CLOAK HOME switches to CLOAK DESKTOP and opens it there.

**Why.** Writing a full window manager with QtWayland would take months before it
matched labwc. cage gives the shell exclusive, full-screen control with no window
chrome, which is what a kiosk-style home screen needs.

**Trade-offs.** Switching modes restarts the compositor (about 2 seconds). Desktop apps
cannot appear on top of CLOAK HOME. If that matters later, replace cage with a QtWayland
compositor in the shell (the planning document's original design) without touching
cloakd.
