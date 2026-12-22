# Getting CLOAK OS onto a device, and updating it without re-imaging

You flash an image once. From then on, every change arrives as a signed update that
CLOAK installs by itself, restarting in about half a minute, with your settings,
users, photos and devices kept. If an update doesn't start properly, CLOAK goes back
to the previous version by itself.

## One-time setup (about 20 minutes)

1. **Put the project on GitHub.** Create a repository (public is simplest; private
   works too, see the end) and push this folder to it.
2. **Make your signing key** on your own computer:
   `python3 tools/cloak-release.py keygen --out ~/cloak-keys`
   * Copy `cloak-signing-key.pub` into `os/keys/`, then commit and push it.
   * In GitHub: Settings › Secrets and variables › Actions › New secret, named
     `CLOAK_SIGNING_KEY`, with the full contents of `cloak-signing-key.pem`.
   * Keep the `.pem` file in a password manager too. Never commit it.
3. **Build the images.** In GitHub: Actions › *CLOAK images* › Run workflow. After
   about 30 to 60 minutes, a release appears with two downloads:
   * `cloak-os-rpi5.img.xz`: Raspberry Pi 5 (microSD card, or an NVMe SSD HAT)
   * `cloak-os-pc.img.xz`: PCs and mini PCs (x86-64, UEFI; turn Secure Boot off)
4. **Flash it.** In Raspberry Pi Imager choose *Use custom* (or use balenaEtcher),
   pick the `.img.xz` file and the card or USB drive. For a PC, flash a USB stick,
   start the PC from it, then use **Settings › Install on this PC** (INSTALL.md).
5. **First boot.** CLOAK grows to fill the disk, shows the logo and opens the welcome
   screen. Then, in **Settings › Updates › Update channel**, enter:
   `https://github.com/<you>/<repo>/releases/latest/download/latest.json`

## How a change gets to your CLOAK

```
  you (or Claude) change the code
        │  git push
        ▼
  GitHub Actions (.github/workflows/updates.yml)
        runs all the tests ── if any fail, nothing is released
        builds cloak-0.1.<n>.cloakupdate and signs it with your key
        publishes it as a GitHub release with latest.json
        │
        ▼  CLOAK checks every 6 hours, or when you tap Check now
  Settings › Updates
        "Ask me first":  a notification on the screen and your phone; you tap Install
        "Overnight":     installs between 3 and 5 am
        "Straight away": installs as soon as it's found
        │
        ▼
  cloak-updater (runs as root, os/overlay/usr/lib/cloak/cloak-updater)
        checks the signature again        ── refuses anything not signed by your key
        unpacks to /opt/cloak/releases/0.1.<n>
        installs any new Debian packages the update needs
        backs up the database, swaps /opt/cloak/current, restarts CLOAK and the screen
        waits for CLOAK to report the new version, and for the screen to stay up
        ✓ done: "CLOAK updated to 0.1.<n>" with what's new
        ✗ problem: puts back the old version, system files and database, restarts,
          and tells you what went wrong
```

The three most recent versions stay on the device. **Settings › Updates › Go back**
returns to the previous one at any time. On the device itself,
`sudo cloak-updater rollback` does the same.

### Changes made here, in Claude

Connect your GitHub repository to this chat (Claude asks for it with its add-repo
step). Then a request like "make the clock bigger and send it to my CLOAK" goes like
this: Claude changes the code, runs the tests, and pushes after you say yes. GitHub
builds the signed update, and your CLOAK installs it as above. Claude never sees your
signing key; GitHub signs the update.

### Changes asked for on CLOAK itself

Ask the assistant on the device ("add a widget that shows bin day"). It builds an
extension (Settings › Developer), which you review and turn on. Extensions install
instantly, with no restart and no update. Bigger changes to CLOAK itself (new
screens, new hardware support) go through the GitHub route above.

### Without GitHub: an update file

`python3 tools/cloak-release.py build --version 0.1.50 --key cloak-signing-key.pem --notes "…"`
makes a signed `.cloakupdate`. Then send it:

* on a developer image, over SSH: `cloak-release.py push FILE --device http://127.0.0.1:8470 --token …`
* or on the device: `sudo cloak-updater install FILE.cloakupdate`

It is checked against your key either way.

## What an update can and can't change

| Can change | Can't change |
| --- | --- |
| CLOAK's program, the screen (QML), the phone app, themes and icons | Your settings, users, PINs, photos, tasks or paired devices (only backed up and restored) |
| CLOAK's own system files: `cloak*` services, `/usr/lib/cloak`, `/usr/share/cloak`, the boot logo | Any other system file, the kernel or the bootloader |
| Add Debian packages it needs, from Debian's signed archive | Which keys the device trusts (`/etc/cloak/update-keys`) |

Debian itself (security fixes, kernel) updates through Debian's normal signed updates.
A complete A/B system update (kernel and all) is planned for later (RAUC).

## Private repositories

GitHub release downloads need a login for private repositories, which CLOAK doesn't
have. Options: make the repository public (the updates are signed, so nobody can push
a fake one), or have the workflow also upload `latest.json` and the update file to
any https storage (Cloudflare R2, S3, your own website) and point the channel there.

## Status

Tested here (pytest, 18 tests in `tests/test_updates.py`, 144 in all):
* signing, tampering and unsafe files
* install and restart
* automatic undo when CLOAK or the screen doesn't come back, with the database restored
* new Debian packages
* going back by hand, and the requests from cloakd
* the channel, download and upload API, and announcing the result

The disk image layout (`make-disk.sh`) was tested with a small stand-in system: right
partition, files and release link.

**Not yet run:** a full image build (it runs on GitHub; this session couldn't download
Debian's packages), booting on a Raspberry Pi 5 or PC, and a real update on hardware.
