# Roadmap

Each milestone ends with every acceptance check passing on a real Raspberry Pi 5, not
only in a VM. Durations are not estimated until hardware and team size are known.

| Milestone | Scope | Status |
| --- | --- | --- |
| **M1 Prototype** | cloakd core services, QML shell (onboarding, sign-in, dashboard, launcher, calendar, notes, tasks, timers, weather, settings, text assistant), 35 themes, layout editor, media (podcasts, Spotify/Apple Music/YouTube/Chrome web apps, Now Playing), desktop mode, Debian image recipe | In progress: see DEVELOPMENT_STATUS.md |
| M2 Platform | One-tap on-device AI install from Settings, bootable disk images for Pi 5 and x86-64, RAUC signed A/B updates, recovery partition, factory reset, encrypted `/data`, Unix-socket API for the shell, NetworkManager over D-Bus, backup and restore | Not started |
| M3 Voice | Wake word "Cloak" (custom openWakeWord model, measured false-accept rate), local speech-to-text, text-to-speech, persistent assistant memory with user review | Not started |
| M4 Home | Device registry, rooms, capabilities, scenes, automations; Zigbee (Zigbee2MQTT), Z-Wave (Z-Wave JS), Matter/Thread, Wi-Fi and BLE devices; modules split into separate processes over MQTT | Not started |
| M5 Media | Sources (podcast RSS, local library, Spotify control via Web API), audio zones, multiroom sync | Not started |
| M6 Apps | Flatpak sandboxing with per-app tokens and permissions, CLOAK Store; extension backends moved into separate unprivileged processes | Not started |
| M7 Connect | Flutter phone app, outbound-only cloud relay, push notifications, sync, household management | Not started |
| M8 Production | Commercial board (Compute Module), certification and licensing, beta households | Not started |

M5 and M6 can run alongside M4 if more than one person is building.

## Next steps in M1

1. Boot the amd64 image in a VM and walk the acceptance checks.
2. Build the arm64 image with the Raspberry Pi kernel and test on the Pi 5 with the
   touchscreen: touch input, virtual keyboard, audio, Wi-Fi join, backlight.
3. Fix what hardware testing finds; update DEVELOPMENT_STATUS.md.
