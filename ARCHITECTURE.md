# CLOAK OS architecture

## Layers

```
 Clients      CLOAK HOME shell (QML) · CLOAK DESKTOP (labwc) · phone app (M7) · apps (M6)
                                   │  HTTP + WebSocket, localhost only
 Gateway      cloakd /api/v1 — token auth, role scopes, permission check on every route
                                   │
 Modules      identity · pim · system · weather · notify · assistant · apps
              (later: voice · home · media · store · link)
                                   │  event bus (in-process now, MQTT when split)
 HAL          display backlight · PipeWire (wpctl) · NetworkManager (nmcli) · timedated
                                   │
 Base         Debian 13 · systemd · Wayland (cage / labwc) · PipeWire · nftables
```

Three rules:

1. **Local first.** Everything except weather and cloud AI works with no internet.
2. **One API.** The shell, the assistant and (later) the phone and third-party apps
   all use the same `/api/v1` and the same permission checks. The assistant runs its
   tools *as the signed-in user*; it can never do more than that user could by tapping.
3. **Hardware is a target, not the design.** Board details are detected in the HAL;
   the same image recipe builds for arm64 (Pi 5) and amd64.

## Processes

| Process | Runs as | Started by | Notes |
| --- | --- | --- | --- |
| `cloakd` | `cloak` | `cloakd.service` | Python/FastAPI on 127.0.0.1:8470. Restarts within 2 s if it dies. Hardened unit (read-only system, no capabilities). |
| `cloak-session` | `cloak` on tty1 | `cloak-session.service` | Loop that starts CLOAK HOME (`cage` + QML shell) or CLOAK DESKTOP (`labwc`), whichever `/run/cloak/session/mode` asks for. |
| QML shell | `cloak` | `cage` | Talks only to `cloakd`. |
| PipeWire | `cloak` user session | systemd user manager (lingering) | Audio for both modes. |
| `llama-server` (optional) | `cloak-llm` | `cloak-llm.service` | On-device AI on 127.0.0.1:8471, no outbound network. Installed by `/usr/lib/cloak/local-ai/install.sh`. |

Milestone 1 runs all modules in one `cloakd` process (ADR 0002). Each module owns its
own tables and talks to others only through the event bus or their Python API, so a
module can move to its own process later without changing the HTTP API.

## Data

- `/var/lib/cloak/cloak.db`: SQLite (WAL). One set of tables per module, versioned
  migrations in each module. Access only through `common/storage.py`, so PostgreSQL
  can replace it if measurements ever justify it.
- `/var/lib/cloak/secrets/vault.key`: Fernet key for the credential vault (0600).
- Times are stored as local wall-clock ISO strings.

## API

Versioned under `/api/v1`. OpenAPI is generated from the code: `docs/api/openapi.json`,
or live at `/api/v1/docs`. Live updates go out on the WebSocket `/api/v1/events` as
`{topic, data, ts}` (topics like `pim.task.created`, `notify.created`,
`system.setting.changed`, `session.mode.requested`).

| Area | Endpoints |
| --- | --- |
| Identity | `auth/status`, `auth/setup` (first run, local only), `auth/login`, `auth/me`, `auth/logout`, `users` |
| PIM | `notes`, `tasks`, `events`, `timers` (timers and alarms) |
| System | `system/settings/{key}`, `system/status`, `system/timezones`, `system/network/wifi`, `system/session/mode` |
| Other | `weather`, `weather/places`, `notifications`, `assistant/message`, `assistant/confirm/{id}`, `assistant/config`, `assistant/key`, `apps`, `health` |

## Permissions

Roles map to scopes (`services/cloak/common/auth.py`):

| Scope | owner | adult | child | guest |
| --- | --- | --- | --- | --- |
| `pim:read` | ✓ | ✓ | ✓ | ✓ |
| `pim:write` | ✓ | ✓ | ✓ | |
| `system:basic` (volume, brightness, layout) | ✓ | ✓ | | |
| `system:admin` (Wi-Fi, time zone) | ✓ | | | |
| `users:admin` | ✓ | | | |
| `assistant:use` | ✓ | ✓ | ✓ | |
| `assistant:configure` (provider, API key) | ✓ | | | |

## Assistant

1. A local parser handles routine commands offline: tasks, notes, timers, alarms,
   today's calendar, weather.
2. Anything else goes to the AI the owner picks in Settings › Assistant:
   - **On this device:** `LocalProvider`, an OpenAI-compatible client for llama.cpp's
     `llama-server` (installed on the device, see `os/local-ai/`) or Ollama on another
     computer at home. Its URL must be this device or a private address.
   - **Claude:** `AnthropicProvider`, the Anthropic Messages API with the owner's key.
   Both implement `begin / complete / add_results`, so the tool loop is shared.
3. Every path acts only through declared tools, each with a required scope.
   Deletions are `sensitive`: they return a pending action that the user confirms
   on screen.

## AI-built extensions (Settings › Developer)

The owner can ask the assistant for a new feature. The chosen AI writes an
**extension**: up to four dashboard widgets (QML) and an optional backend (a FastAPI
router). Extensions add to CLOAK; they cannot change the base OS, packages or CLOAK's
own code.

```
request ─► AI writes files (submit_extension tool, given SDK_GUIDE)
        ─► static checks ── fail ─► problems sent back to the AI, one retry
        ─► proposal in extensions/staging/  (nothing runs)
        ─► owner reviews code on screen + enters PIN
        ─► extensions/active/<id>/<version>/, backend hot-mounted at /api/v1/ext/<id>/,
           shell reloads widgets ── "Roll back" swaps the previous version back in
```

Checks (`services/cloak/extensions.py`): file names and sizes; manifest schema;
Python parsed with an import allowlist and banned names (`open`, `eval`, `exec`,
`getattr`, dunder attributes…); QML import allowlist and banned APIs
(`XMLHttpRequest`, `Loader`, `file:`…); `qmllint` when available; the backend is
imported in a throwaway process first. Extension backends get a per-extension
key-value store (`kv`) and require a signed-in user. Widgets get the theme and a
narrow API object that blocks account, key, developer and network paths. A backend
that fails to load, or that crashed `cloakd` while loading, is turned off and the
owner is notified.

## Appearance

`services/cloak/data/themes.json` is the single source of 35 themes, 9 widget
styles, fonts, accents and wallpapers; cloakd serves it at `/api/v1/system/looks`
and the web demo embeds it. A theme names its colours, its font and a **style**
(flat, outline, soft, glass, neon, luxe, brutal, bubbly, terminal) that decides card
borders and their colour, accent glow, hard or soft shadows, HUD corner marks,
header lettering and rule, button shape and clock weight. `Theme.apply()` in the
shell maps it onto every component. The household chooses a theme and, optionally,
an accent; fonts and shapes are not separately adjustable by design. Fonts come from
Debian packages or are bundled in `shell/fonts` (SIL Open Font Licence, licences
alongside). Photos for wallpapers are re-encoded to plain JPEG (≤2560 px, no
metadata) before they are stored.

## Media

```
Media screen ─► Podcasts (CLOAK): iTunes Search API → RSS (defusedxml) → mpv (JSON IPC)
             └► Spotify / Apple Music / YouTube / Chrome:
                cloakd writes /run/cloak/session/launch/*.json
                → cloak-session-agent (in the session) focuses the window (wlrctl)
                  or starts Google Chrome --app=<site> with CLOAK's browser profile
Now Playing / controls / assistant ─► MPRIS via playerctl (every player) + mpv
```

Spotify and Apple Music need Chrome's Widevine component (Chromium on ARM lacks
it); cloakd reports that plainly instead of opening a page that can't play.

## Session modes

```
cloak-session loop
  mode=home    → labwc (labwc-home): shell full screen, app windows on top  (ADR 0004)
  mode=desktop → labwc (+ waybar taskbar, fuzzel launcher, Chromium, pcmanfm-qt, foot)
                 "CLOAK" button → cloak-mode home → labwc --exit
```

Launching a desktop app from CLOAK HOME writes its id to `/run/cloak/session/open-app`
and switches to CLOAK DESKTOP, which opens it (ADR 0003).

## OS image

`os/image/build.sh` runs `mmdebstrap` against Debian 13 with the package lists in
`os/image/packages/`, then `customize.sh` installs the overlay, `cloakd`, the shell,
enables the services, creates the `cloak` user via `systemd-sysusers`, locks root and
installs no SSH server. Milestone 2 turns the root filesystem into a signed,
read-only A/B image with RAUC and a recovery partition.

## Commercial and licensing risks

Carried from the planning doc; none affect Milestone 1 code, all must be cleared
before sale: Spotify and Apple Music playback terms, Matter and Z-Wave certification,
radio approval (use pre-certified modules / Compute Module), the "Cloak" wake word's
false-accept rate, a trademark search for the name, and Open-Meteo's terms (free for
non-commercial use; a commercial product needs their paid plan or another provider).
