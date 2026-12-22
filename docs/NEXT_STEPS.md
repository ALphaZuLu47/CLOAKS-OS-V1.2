# Next steps: a downloadable image you can keep updating

Goal: flash CLOAK OS once, then change and update it from then on without ever
re-imaging. Everything below is the plan; items marked **built** exist in this repo.

## How updates will work (no reinstalling)

CLOAK is split so that the part you change often is small and replaceable:

| Layer | What's in it | How it updates |
| --- | --- | --- |
| CLOAK itself | `cloakd` (Python), the QML shell, the phone app, themes | A `cloak` Debian package from your own signed apt repository. Settings › Updates › Check now, or automatically at night. Takes seconds and restarts only CLOAK. |
| Your own tweaks | AI-built extensions, widgets, themes, settings | Live, from Settings › Developer and the assistant. Already **built** (extensions install without a restart). |
| Debian underneath | Kernel, Qt, drivers, security fixes | Normal Debian security updates through the same apt run. |
| Whole system (later, M2) | Everything at once | RAUC A/B: the new system is written to the spare half and the old half stays as a fallback. |

Safety net for every update:

1. Before an update, CLOAK snapshots its code and `/var/lib/cloak` (Btrfs snapshot,
   or a copy on ext4).
2. After the update, CLOAK checks itself: cloakd answers `/health`, the shell starts,
   and the phone server answers.
3. If any check fails within 2 minutes, it rolls back to the snapshot and tells you
   what failed. Recovery mode (already in the demo) can also roll back by hand.

The development loop this gives you:

1. You ask for a change (here, or in Claude Code on your PC).
2. The change is committed to your GitHub repository.
3. GitHub Actions runs the tests, builds the `cloak` package and signs it.
4. Your CLOAK picks it up from Settings › Updates. No image, no USB stick.

There will also be a **developer channel**: Settings › Developer › Follow a GitHub
branch, which installs every new commit on that branch after the tests pass. That's
the quickest loop while you're still shaping things.

## Steps to the first downloadable image

1. **Updater**: **built**. Signed update bundles, the root installer with health
   check and automatic undo, Settings › Updates, and the GitHub workflow that turns
   every push into an update. See docs/UPDATES.md.
2. **Bring the demo features into the real shell**: per-theme layouts, editable
   widget grid, users and lock screen, task lists and assignees, photos, App Store,
   screen saver and recovery. The backend for most of these exists; the QML screens
   for some of them don't yet.
3. **Bootable disk images**: **built, not yet run end to end**. `build.sh` plus
   `board.sh` make the system; `make-disk.sh` turns it into a flashable `.img` for
   Raspberry Pi 5 or PC. The `images.yml` GitHub workflow runs both and publishes the
   downloads. The USB stick installs CLOAK on a PC's own disk from Settings › Install on this PC (docs/INSTALL.md).
4. **Hardware test**: a Pi 5 with a touchscreen and an x86 mini PC, walking the
   acceptance checks in DEVELOPMENT_STATUS.md (touch, keyboard, audio, Wi-Fi,
   screen resolution and rotation, Zigbee/Z-Wave sticks, phone pairing and push).
5. **Releases**: **built**. Actions › CLOAK images builds both images and attaches
   them to a release with checksums. You download the `.img.xz` and flash it with
   Raspberry Pi Imager or balenaEtcher.

## Phone apps

**Built:** the CLOAK phone app is a web app installed from the browser (iPhone:
Safari › Share › Add to Home Screen; Android: Chrome › Install app). It gets
notifications, works on mobile data through the tunnel, and updates whenever CLOAK
updates. Settings › Phones shows a code to scan and the install steps.

App Store and Google Play versions are optional extras: the same app wrapped with
Capacitor. Google Play needs a developer account (one-off fee). The App Store needs
an Apple Developer account (yearly fee) and a Mac or a cloud Mac build service.
Nothing about CLOAK has to change for them.

## Remote access

**Built:** `os/remote-access/setup-cloudflare-tunnel.sh` (needs a domain on
Cloudflare) and `setup-tailscale.sh` (needs the Tailscale app on each phone). Both
publish only the phone server; your router stays closed. Not yet run on hardware.
