# Hardware support

CLOAK OS is built on Debian 13 with its standard Linux kernel (PC) or Raspberry Pi's
kernel (Pi 5). The kernel contains the device drivers. The image adds the firmware
files, services and codecs listed in `os/image/packages/hardware.txt` (both boards),
`amd64.txt` (PC) and `arm64.txt` (Pi). Every package name is checked against Debian
13's package index.

| Area | What's covered | Compared with Windows 11 |
| --- | --- | --- |
| Wi-Fi | Intel, Realtek, Qualcomm/Atheros, Broadcom, MediaTek, Marvell, TI, Pi 5 built-in | Same chip families. A very new chip can need a newer kernel than Debian ships |
| Ethernet | Intel, Realtek, Broadcom and other kernel drivers; USB adapters and docks | Same |
| Mobile data | USB 4G/5G modems and phone tethering (ModemManager) | Same |
| Bluetooth | Intel, Realtek, Broadcom, MediaTek, Pi 5; headphones, speakers, keyboards, mice, controllers, file transfer | Same |
| Graphics | Intel, AMD and NVIDIA (open driver) with OpenGL and Vulkan; multiple screens; rotation and scaling | Intel and AMD: same. NVIDIA: works for the desktop and video, but games run slower than with NVIDIA's own driver (see below) |
| Video playback | Hardware decoding (VA-API, VDPAU); H.264, H.265, VP9, AV1, MP3, AAC, FLAC | Same formats |
| Sound | Built-in laptop and PC audio (Intel SOF included), HDMI and DisplayPort audio, USB and Bluetooth audio | Same |
| Webcams | USB (UVC) webcams | Same. Some laptops' newest built-in IPU6 cameras aren't supported yet |
| Storage | SATA, NVMe, USB drives, SD cards; NTFS (Windows disks), exFAT, FAT, ext4, Btrfs | Same, plus Linux formats |
| Printers and scanners | Network and USB printers and scanners without drivers (IPP Everywhere, AirPrint, eSCL) | Most printers from the last 10 years. Some old USB-only printers need a driver |
| Phones | Files over USB (MTP), mobile hotspot | Same |
| Laptops and tablets | Battery, power modes, lid, brightness, touchscreens, pens, rotation and light sensors, Thunderbolt/USB4 docks | Same |
| Device firmware updates | fwupd (LVFS), the service many makers also use through Windows Update | Similar, for devices whose makers publish to LVFS |
| CPU security fixes | Intel and AMD microcode | Same |
| Languages | Fonts for every script, and colour emoji | Same |

## Not included, or different

* **NVIDIA's own driver** (best for gaming): not in the image, because it's large and
  must be rebuilt for each kernel. The open driver is used instead. It can be added
  later as an option for PCs with NVIDIA graphics.
* **Windows Hello** face or fingerprint sign-in: CLOAK uses PINs, so there's no
  fingerprint or face sign-in.
* **Secure Boot**: turn it off on PCs for now. The boot loader isn't signed with
  Microsoft's key yet.
* **Brand-new hardware** (released in the last few months) may need a newer kernel than
  Debian 13's. Debian's backports provide one; CLOAK could offer it as an update.

## Status

The package lists are checked against Debian 13's index. None of this has been tried on
real hardware yet. Each first boot on a new PC tells us what works, and a missing
piece can usually be added with an update instead of a new image.
