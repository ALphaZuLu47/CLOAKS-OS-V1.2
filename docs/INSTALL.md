# Installing CLOAK OS on a PC (from Windows)

You need: a GitHub account (free), a USB stick of 16 GB or more (it gets erased), and a
PC with a 64-bit Intel or AMD processor and a disk of 16 GB or more for CLOAK.

## 1. Put the project on GitHub (once, about 10 minutes)

1. Sign in at github.com and create a new repository called `cloak-os`. Public is
   simplest; see UPDATES.md for private ones.
2. Install **GitHub Desktop**, sign in, and choose *File › Add local repository*. Pick
   the unzipped `cloak` folder (choose *create a repository* if asked), then
   *Publish repository* to `cloak-os`.
3. Make your update signing key (UPDATES.md, step 2) and add it to GitHub as the
   secret `CLOAK_SIGNING_KEY`. Do it now, so the CLOAK you install can update itself.

## 2. Build the image (about an hour; GitHub does the work)

On github.com, open your repository, then **Actions › CLOAK images › Run workflow ›
Run workflow**. When it shows a green tick, go to **Releases** and download
`cloak-os-pc.img.xz`. Leave it compressed.

If it shows a red cross instead, open it, copy the red error text and send it to
Claude to fix.

## 3. Put it on the USB stick (5 minutes)

Install **balenaEtcher** (or **Rufus**: choose *DD image* mode when it asks). Pick
`cloak-os-pc.img.xz`, pick the USB stick (double-check it's the stick), and flash.
Windows may then say the stick needs formatting: click **Cancel**. Windows can't read
CLOAK's disk format, which is normal.

## 4. Start the PC from the stick

1. **Turn off Secure Boot**: restart into the PC's setup (usually F2 or Del while it
   starts), find *Secure Boot* (often under Boot or Security), set it to *Disabled*,
   then save and exit.
2. With the stick plugged in, restart and open the **boot menu** (usually F12, F11, F8
   or Esc; Dell F12, HP F9, Lenovo F12, ASUS F8, Acer F12, MSI F11), then choose the
   USB stick (it may be listed as *UEFI: SanDisk…*).
3. CLOAK starts from the stick. Nothing on the PC's own disk has changed yet. Go
   through the welcome steps: Wi-Fi, your name and PIN, and where you live.

This is a good moment to check that Wi-Fi, sound, the screen and Bluetooth work on
this PC (HARDWARE.md).

## 5. Install it on the PC's disk

**Settings › Install on this PC** (a notification points there too):

1. Choose the PC's disk. The USB stick is never offered, and disks too small are
   greyed out.
2. Read the warning. **Everything on that disk is erased, including Windows.** Back up
   anything you want to keep first.
3. Switch on *I understand this disk will be erased*, then tap **Erase and install**.
   It takes a few minutes.
4. When it says *CLOAK is installed*, tap **Restart now**, and take out the USB stick when the screen goes dark.

The PC now starts CLOAK from its own disk, with your household, Wi-Fi and settings
already there. Keep the USB stick: it can install CLOAK again, or on another PC.

## 6. Updates from now on

You never need a new image for this PC. In **Settings › Updates**, enter your update
channel (UPDATES.md). Changes made with Claude are pushed to GitHub, GitHub builds
a signed update, and CLOAK installs it and restarts by itself.

## If something goes wrong

* **The stick doesn't show in the boot menu**: check Secure Boot is off, and that the
  PC boots in UEFI mode (not *Legacy* or *CSM*).
* **Black screen after the logo**: restart, open the boot menu, and pick the stick
  again. Then send Claude the PC's make and model (some graphics cards need a
  setting).
* **No Wi-Fi**: use an Ethernet cable for now, and send Claude the Wi-Fi card's name
  (in a Windows PC, Device Manager › Network adapters).
* **Want Windows back**: use Microsoft's *Media Creation Tool* to make a Windows USB
  stick and reinstall Windows.

Status: the installer is tested here against disk images (tests/test_installer.py) and, from
the real USB stick, in a virtual PC with an NVMe drive. It hasn't yet been confirmed on a real PC.
