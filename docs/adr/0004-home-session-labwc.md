# ADR 0004: CLOAK HOME moves from cage to labwc

**Supersedes** the CLOAK HOME half of ADR 0003.

**Decision.** CLOAK HOME now runs under labwc, like CLOAK DESKTOP, with its own
configuration (`/usr/share/cloak/labwc-home`): the QML shell is a frameless window
that fills the screen, and app windows (Spotify, Apple Music, YouTube, Chrome) open
maximised on top of it with a large title bar. Minimising an app returns to the shell
while it keeps playing; Now Playing and the assistant control it over MPRIS; tapping
Spotify again brings its window back (`cloak-session-agent` + `wlrctl`).

**Why.** The owner asked for Spotify, Apple Music, YouTube and Chrome "integrated".
Under cage, only one app can be on screen and nothing can run behind the shell, so
music would stop whenever you went Home. labwc gives proper windows, background
playback and the wlr-foreign-toplevel protocol for refocusing, at no extra cost: it is
already in the image for desktop mode.

**Trade-offs.** The shell is now an ordinary window, so a misbehaving app could cover
it; the title bar's minimise button and the Super+H key always return Home. The window
rules match the shell by its title ("CLOAK") and Chrome by app_id; both are untested on
hardware and may need adjusting. cage stays installed as a fallback kiosk.
