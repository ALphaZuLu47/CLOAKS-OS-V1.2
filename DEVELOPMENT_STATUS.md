# Development status

**Milestone 1: bootable prototype — code complete, not yet tested on hardware.**
Last updated 2026-12-19.

Nothing below is described as working unless it was run. "Tested" says where.

## Where things were tested

| Environment | What it is |
| --- | --- |
| Dev workspace | Ubuntu 24.04 x86-64 container, no display, no audio, no radios, no NetworkManager |
| Image chroot | The amd64 root filesystem built by `os/image/build.sh`, entered with `chroot` (Debian 13: Python 3.13, FastAPI 0.115, Qt 6.8.2) |
| Offscreen render | Shell rendered with Qt's offscreen platform (PySide6 6.12) against a live `cloakd`, screenshots inspected |
| Not yet | A VM booting the image, or a Raspberry Pi 5 |

## Status by component

| Component | Status | Evidence |
| --- | --- | --- |
| cloakd API | Working | 114 pytest tests pass in the dev workspace (95 of them were also run inside the image chroot on Debian 13's own packages; the smart-home tests haven't been run there yet). Earlier: The first 47 (before the on-device AI and extensions work) also passed inside the image chroot on Debian's own packages; the new ones have not been run there yet. |
| Users, PINs, lockout, roles, tokens | Working | Tests: setup refused from network, lockout, role limits, hashes only in DB |
| Credential vault | Working | Tests: key file 0600, secret not present in DB bytes, never returned by API |
| Calendar, notes, tasks | Working | Tests, plus data survives a process restart |
| Timers and alarms → notifications | Working | Test, plus live check: 2-second timer fired → `notify.created` over a real WebSocket |
| Live event WebSocket | Working | Test and live check. Bug found and fixed: uvicorn needed `websockets` |
| Weather (Open-Meteo) | Working | Place search and a live forecast both received from the real service and shown on the dashboard (earlier attempts were rate-limited from this workspace; the "busy" state was shown honestly). Offline and rate-limited states tested. |
| Assistant, offline commands | Working | 14 phrasing tests; end-to-end via API |
| Assistant, cloud (Claude) | Logic tested, live untested | Tool-use loop, confirmation for deletions and error handling tested against a recorded-shape fake. **No real API call made** (no key available here). |
| Assistant, on device (llama.cpp) | cloakd side tested; model server not yet run | `LocalProvider` tested against OpenAI-format responses: tool calls, stripped "thinking" text, malformed arguments from a small model, confirmations, server down, offline mode, home-network-only URL. The Qwen3 1.7B model was downloaded and its SHA-256 matched Hugging Face's listing. **Building llama.cpp in this workspace was blocked by an automatic safety check**, so `install-local-ai.sh`, `cloak-llm.service` and real model answers are untested. |
| Appearance: 35 themes, 9 widget styles, theme fonts, accent, wallpapers, columns | Working (API and shell) | Tests for validation, wallpaper re-encoding (resize, location metadata removed), USB path restriction, bundled font licences. Rendered in the real shell for several themes with zero QML warnings; loads cleanly on Qt 6.8. Bundled fonts verified loading. Touch untested. |
| Layout editor (hold to pick up and drag, arrows, size and look previews, revert, add) | Working in shell render with real touch and mouse events | Hold, drag, drop, revert and picker driven through Qt's test input; layout validation tests |
| Podcasts | Working against the live directory | Live search of Apple's podcast directory returned real shows with artwork; RSS parsing and XML-attack refusal tested. Playback through mpv untested here (no mpv/audio in the workspace); the API says so clearly. |
| Now Playing and media controls (MPRIS) | Working in the dev workspace; on the hub from 0.1.11 | Real Chromium under labwc: title, artist, cover and position read, play/pause/next obeyed, with cloakd in its service's bare environment. Before 0.1.11 cloakd never found the session's players |
| Spotify, Apple Music, YouTube, Chrome web apps | Written, untested | cloakd side tested (Chrome/Chromium detection, DRM requirement, launch queue); the session agent's command building and allowlist tested. `install-chrome.sh`, the agent in a real session, window focusing and the new labwc Home session (ADR 0004) need a real device. Whether Spotify/Apple Music play in Chrome on the Pi depends on Google's ARM64 Chrome build. |
| AI-built extensions | Working (API and shell) | 21 tests: static checks (13 bad-code cases rejected), developer mode off by default, owner-only, PIN required, install, hot update, rollback, disable, remove, AI self-correction retry, failed proposals refused, building through the assistant, crash-on-load recovery. Live check on the real server: proposal staged, review screen rendered, wrong PIN refused, installed, backend answered, widget loaded on the home screen. Code generation by a real model not yet run (needs a key or the on-device model). |
| Settings | Working (storage, validation, permissions) | Tests |
| Brightness, volume, time zone, Wi-Fi | Written, hardware untested | The workspace has no backlight, PipeWire or NetworkManager; the API correctly reports "not available" there. Wi-Fi join uses `nmcli connection up passwd-file`; whether NetworkManager keeps that password across reboots must be checked on hardware. |
| Installed-app listing | Working | Test with sample `.desktop` files |
| QML shell: onboarding, sign-in, home, launcher, calendar, tasks, notes, timers, weather, settings (incl. Assistant and Developer), assistant, notifications, extension widgets | Renders | Every screen rendered against live data with zero QML warnings on Qt 6.12, and loaded with zero warnings on the image's Qt 6.8.2. **Touch input, the on-screen keyboard and real-display performance are untested.** |
| Dashboard customisation (add, remove, resize widgets) | Written, untested by interaction | Layout validated by API tests; edit mode not yet exercised by touch |
| Session launcher (`cloak-session`), cage, labwc desktop mode, mode switching | Written, untested | Scripts pass `sh -n`; labwc XML parses. Requires a real boot. |
| systemd units, polkit rule, nftables firewall | Written, partly checked | Units install and enable in the image; firewall and polkit untested at runtime |
| amd64 root filesystem | Builds | `mmdebstrap` build succeeded (1.6 GB): every package resolved, kernel 6.12 installed, `cloak` user created, services enabled, root locked, no SSH. Built *before* the `python3-websockets` fix; the package is confirmed to exist in Debian 13 but the image has not been rebuilt since. |
| Bootable disk image (amd64 or Pi) | Not started | Partitioning, bootloader and A/B layout are Milestone 2 work |
| arm64 / Raspberry Pi 5 build | Written, untested | Needs the Raspberry Pi archive key in `os/boards/rpi5/` and network access to archive.raspberrypi.com |

## Milestone 1 acceptance checks

| Check | Result |
| --- | --- |
| Power-on to home screen, no Linux text, under 20 s on Pi 5 | Not yet testable (no disk image) |
| Clock and date correct after setup | Clock renders; network time untested |
| Weather shows real data, with a clear offline state | Offline/error state verified; live forecast not yet seen |
| Calendar, notes, tasks: create, edit, delete, survive reboot | Pass (API and restart test) |
| Launcher opens every CLOAK app and a desktop app | CLOAK apps: pass (render). Desktop app: untested |
| Settings change Wi-Fi, brightness, volume, time zone | Untested on hardware |
| Assistant answers and creates a task and an event | Pass offline; cloud path untested live |
| Desktop mode runs Chromium and files; switching back keeps data | Untested |
| A killed service restarts within 5 s | `Restart=always`, `RestartSec=2` set; untested |
| API keys encrypted, never in logs or API | Pass (tests) |
| Tests pass in CI for both architectures | Tests pass on amd64; CI and arm64 not set up |

## Blocked in the development workspace

- Building llama.cpp (`cmake` of `llama-server`) was refused by an automatic safety
  check. The source (release b13527) and model are ready; the first build should run on
  the device with `/usr/lib/cloak/local-ai/install.sh`.
- Rebuilding the amd64 image after the `python3-websockets` fix was refused by an
  automatic safety check (the command also deleted the extracted test copy).

## Known issues

- CLOAK HOME moved from cage to labwc (ADR 0004) and this has not booted yet: the window rule that makes the shell full screen matches its title and may need adjusting on hardware.

- Dashboard edit mode uses a resize button that cycles sizes; there is no drag-to-reorder yet.
- The calendar shows one day at a time with a week strip; no month view.
- Assistant conversation history is in memory only and is lost on restart.
- Time zone defaults to UTC until set during or after onboarding (onboarding does not ask yet).
- Extension widgets fill a small card; there is no full-screen extension app yet.
- The on-device installer prints instructions for a terminal; a one-tap install from Settings is planned for Milestone 2.
- See SECURITY.md for security gaps that must close before production.


## Smart home (CLOAK HOME) and app icons

| Area | State |
|---|---|
| Device model, rooms, scenes, automations, permissions, PIN unlock | Done, tested (19 tests) |
| Zigbee via Zigbee2MQTT | Done, tested against Z2M message fakes. Multi-gang switches show their first gang only. Not run with a real stick |
| Z-Wave via Z-Wave JS Server | Done, tested against a fake server socket (handshake, values, S2 PIN). Not run with a real stick |
| Matter via the matter.js server | Done, tested against Matter-server message fakes, incl. bridges. Not run with real devices. The Python Matter server was archived June 2026; its matter.js replacement keeps the same WebSocket API |
| Bluetooth: peripherals (home/bluez.py, BlueZ over D-Bus) and BTHome sensors (bleak) | Tested against a stand-in BlueZ on a real message bus (tests/fake_bluez.py), not yet with a real radio | A speaker that announces itself twice (app beacon and sound side) is shown once and the sound side is paired |
| Settings › Bluetooth, USB devices, Sound | Sound: choosing and testing outputs run against real PipeWire. USB: tested with a made-up /sys | tests/test_peripherals.py |
| Live Home radar modules: tap or drag to place, turn by hand, start over, remove and add back, suggested spots (planned or worked out per floor), direction found from walking paths | Done | Real house file with a simulated walker: 1 wrong in about 525 when it says it is sure (ideal paths; a real radar is messier), and a pretend radar through the real hub and page. Direction finding NOT yet confirmed with a real module |
| Live Home lighting: follow the sun, always bright, or lights only; a lit lamp lights its whole room, and the home screen widget follows | Done | Real house file in Chromium (software 3D), with and without lights; look and speed on the hub's own graphics NOT yet confirmed |
| Live Home widget in 3D | Working in the dev workspace | Stills taken by headless Chromium of a real house file in 10 to 12 s, lamps and people layered in QML |
| Wi-Fi: Shelly Gen2+, WLED, mDNS discovery | Done, tested with HTTP fakes. Zeroconf discovery not run on a real network |
| Voice and AI control (control_device, device_status, activate_scene) | Done, tested. Unlocking by voice is refused by design |
| Radio services install (Node 24, Zigbee2MQTT 2.14.3, Z-Wave JS Server, matter.js server), udev auto-start, units, firewall | Written; stick detection tested with simulated USB names. Installer NOT run |
| Thread border router on the hub | Not done (OTBR isn't in Debian); use an existing border router |
| Shell: Home app, device controls, add-device flows, automations builder, widget | Done; renders with no QML warnings under PySide6 |
| Themed CLOAK app icons (9 styles, live Calendar/Clock/Weather) | Done; drawn without GPU shaders so they render anywhere |
| Official third-party icons | Done: taken from the installed app (Chrome) or the service's own web-app manifest, cached; tested with a fake site |
| Simulated devices for development (CLOAK_HOME_DEMO=1) | Labelled "Demo (simulated)"; never enabled in the image |


## Phones, remote access and display

| Area | State |
|---|---|
| Phone pairing (one-time QR code, 10 minutes, rate-limited), phone-only server on 127.0.0.1:8472 | Done, tested. Phones can't pair radios or change settings; unlocking must be allowed per phone and needs a PIN |
| Tasks from the phone: lists, assignees, sync with the screen | Done, tested |
| Push notifications (Web Push, VAPID, aes128gcm) for finished tasks, new tasks for you, CLOAK alerts, leak/smoke/door alerts | Done, tested end to end by decrypting with the phone's keys against a fake push service. Not yet sent through Apple's or Google's real push service |
| Phone app (installable web app, iPhone and Android), offline queue, install guides, demo mode | Done, click-tested in jsdom as iPhone and Android. Not yet installed on a real phone |
| Settings › Phones: scan-to-install code, connect-a-phone code, connected phones, test push, remote address | Done; renders with no QML warnings; the QR code decodes to the right link |
| CLOAK Link: phones from anywhere with nothing to set up (`services/cloak/link`, end-to-end encrypted through public relays) | Done. Tested with misbehaving relays, and with a real browser over the real relays. Not yet tried on a real iPhone or Android phone |
| Optional own address: Cloudflare Tunnel and Tailscale setup scripts (phone server only) | Written, syntax-checked. NOT run |
| Display: automatic resolution and size from the screen's EDID, manual resolution/size/rotation/text size, 15-second confirm-or-undo | Done, tested with simulated screens (4K TV, monitors, laptop, 7" panel, projector). wlr-randr on real screens NOT run |
| Portrait screens | Real shell: dashboard drops to 2 columns and the clock shortens the date. Demo: switches to the stacked layout. Other screens not yet checked in portrait |
| Updater (signed apt repo, snapshot and rollback) | Planned; see docs/NEXT_STEPS.md |


## Updates and images

| Area | State |
|---|---|
| Signed update bundles (Ed25519), `tools/cloak-release.py` keygen/build/channel/push | Done, tested |
| Root installer `cloak-updater`: releases in /opt/cloak, database backup, allowed system files only, Debian packages, health check (cloakd version and screen), automatic undo, rollback by hand, keeps 3 versions | Done, tested on a simulated system. NOT yet run on a device |
| cloakd Settings › Updates: channel, check, download with checksum, upload, ask/overnight/automatic, notifications after restart | Done, tested |
| Shell Settings › Updates screen | Done; renders against the real backend |
| GitHub workflows: updates.yml (tests, sign, release) and images.yml (Pi 5 and PC images) | Written, YAML-checked. NOT yet run on GitHub |
| Disk images: board.sh (systemd-boot on PC, Pi 5 firmware), make-disk.sh (systemd-repart), grow on first boot | Layout tested with a small stand-in system. Full build and boot NOT yet run |
| PC installer: live USB stick, Settings › Install on this PC, erase confirmation, copies the household and settings, boot menu entry (installer_core.py, cloak-installer.service) | Done; 0.1.12 and older always failed on a real PC with "the new partitions didn't appear" (lsblk answers with a flat list unless NAME is asked for). Fixed, and run from the real stick image in a virtual PC: installed on a 250 GB NVMe drive in 5.5 minutes, started without the stick, household, PIN and tasks carried over. NOT yet confirmed on a real PC |


## Hardware support (docs/HARDWARE.md)

| Area | State |
|---|---|
| Wi-Fi, Bluetooth, graphics, sound, video codecs, printers, storage, laptop power, device firmware updates (os/image/packages/hardware.txt, amd64.txt, arm64.txt) | Package lists written; every name checked against Debian 13's index (PC and Pi). NOT yet tried on hardware |
| Fixed: `fonts-ibm-plex` doesn't exist in Debian 13 and would have stopped the image build; `fonts-sora` (Zen theme) was missing | IBM Plex Serif now bundled; IBM Plex Sans replaced by Instrument Sans (bundled, OFL) |
| NVIDIA's own driver, Secure Boot signing | Not included (see HARDWARE.md) |


## Keyboard and mouse in the touch screen mode

| Area | State |
|---|---|
| Detection of keyboards, mice, touchpads and touchscreens (inputdev.py, /system/input, hot-plug every 4 s) | Done, tested with real-format kernel device lists |
| Pointer hidden in touch mode, shown on mouse movement; hover highlights and pointing-hand cursor on buttons, rows, cards and toggles | Done; checked by driving the real shell with simulated mouse events |
| On-screen keyboard: Automatic (hidden while a keyboard is connected), Always, Never | Done, checked both ways |
| Tab / Shift+Tab focus with focus rings, Enter/Space to press, PIN typing, Esc back, Ctrl+Home, Ctrl+Space, Ctrl+, and Ctrl+Shift+A, right-click to edit the home screen | Done; checked by driving the real shell with simulated keys |
| Settings › Keyboard and mouse | Done |
| Same behaviour in the interactive demo | Done, click-tested |
