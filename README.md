# CLOAK OS

*Intelligence, in plain sight.*

CLOAK OS is a Debian-based appliance operating system for a home hub: a touchscreen
home dashboard, a personal assistant, and (in later milestones) smart-home control,
media and a phone app. It boots straight into its own interface; customers never see
Linux.

This repository is at **Milestone 1: bootable prototype**. See
[DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) for exactly what works and what has
been tested where.

## What's here

| Path | What it is |
| --- | --- |
| `services/` | `cloakd`, the core daemon (Python, FastAPI): API gateway, users and permissions, calendar, notes, tasks, timers, settings, weather, notifications, assistant (on-device or Claude), AI-built extensions |
| `shell/` | The CLOAK HOME touchscreen interface (Qt 6 / QML) and the design system |
| `os/` | Debian image build (`mmdebstrap`), systemd units, boot-to-shell session, desktop mode (labwc), firewall, on-device AI installer (`os/local-ai/`) |
| `tests/` | Service test suite (pytest) |
| `docs/` | API reference, design tokens, architecture decision records |

## Run it on a development machine

Requirements: Python 3.11+, Qt 6.5+ with QML modules (or `pip install PySide6`).

```sh
pip install fastapi uvicorn httpx pydantic cryptography pytest pytest-asyncio
# 1. the services
CLOAK_DATA_DIR=./.data CLOAK_SESSION_DIR=./.data/session PYTHONPATH=services python3 -m cloak
# 2. the shell, in a 1280x800 window
tools/run-shell.sh
```

First run shows onboarding: name, PIN, weather location. API docs are at
<http://127.0.0.1:8470/api/v1/docs> while `cloakd` runs.

Run the tests:

```sh
cd services && python3 -m pytest
```

## Looks

Settings › Appearance has 47 themes (Harbor, Onyx, Titanium, Velvet, Futuristic, Luxury,
Brutalist, Zen and more). Each brings its own font and shapes; you change the accent.
**Style** switches between *New* (room lights with a slider and swatches, a thermostat
ring, a sky that follows the weather, a live floor plan) and *Original*, the look CLOAK
started with, kept as it was in `shell/ui/classic/`. Each remembers its own arrangement of
widgets. Apps sit along the bottom or down the side. The pencil on the home screen moves,
resizes, adds and removes widgets.

Settings › Wallpaper is a browser: over 230 hand-picked photos and paintings in ten
categories, search in Wikimedia Commons, NASA and the Art Institute of Chicago (no
account or key needed), live wallpapers, adaptive ones that follow the real sky or the
theme, the CLOAK OS logo, and your own photos. Choose one for the home screen, one for
after dark and one for the resting screen. Credits: [docs/WALLPAPERS.md](docs/WALLPAPERS.md).

## Live Home

The whole house in 3D, live: lights, locks, sensors and cameras where they really are,
people from the radar modules, what just happened, a replay of the last day, and Home,
Night and Away. Open it from the dock, the widget, or ask for "a home report". It needs a
`.cloakhouse` file of your house (add it in Live Home, or copy it to the USB stick's
CLOAK-LIVE drive), which stays on the device and never belongs in this repository.

## Media

The Media screen opens **Spotify**, **Apple Music**, **YouTube** and **Google Chrome**
(their official web players in Chrome) and CLOAK's own **Podcasts** player (Apple's
podcast directory + RSS). Apps keep playing when you go back Home; the mini player,
the Now Playing widget and the assistant ("pause", "next", "open Spotify", "play
Quiet Hours podcast") control them. Install Chrome once with
`sudo os/apps/install-chrome.sh`; Spotify and Apple Music need it.

## The assistant's AI

Settings › Assistant offers **Off**, **On this device** (an open model running on the
CLOAK itself, no key, nothing leaves home: see [os/local-ai/README.md](os/local-ai/README.md))
or **Claude** (needs an Anthropic API key).

## New features by asking

Settings › Developer › "Let the assistant build features". Then ask, on screen or to
the assistant: "add a widget that shows which bin goes out this week". The AI writes
an extension, CLOAK checks it, you read it and enter your PIN, and it's live with no
reboot. Every install can be rolled back. See ARCHITECTURE.md and SECURITY.md for
what extensions can and can't do.

## Build an image

```sh
sudo apt install mmdebstrap debian-archive-keyring qemu-user-static binfmt-support
sudo os/image/build.sh amd64 cloak-amd64.tar      # x86-64 / VM
sudo os/image/build.sh arm64 cloak-arm64.tar      # Raspberry Pi 5 (see DEVELOPMENT_STATUS.md)
```

## Documents

- [ARCHITECTURE.md](ARCHITECTURE.md): how the system fits together
- [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md): what's done, tested and untested
- [ROADMAP.md](ROADMAP.md): milestones
- [SECURITY.md](SECURITY.md): security model and known gaps
- [docs/api/](docs/api/): OpenAPI reference
- [docs/adr/](docs/adr/): architecture decisions
