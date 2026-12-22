#!/bin/sh
# mmdebstrap customize hook: make the root filesystem at $1 bootable on board $2 (pc|rpi5).
# The disk itself is made afterwards by make-disk.sh. NOT YET TESTED ON HARDWARE.
set -eu
ROOT=$1
BOARD=$2
# The PC image is a "live" USB stick: its partitions are named cloak-live-*, so a CLOAK
# installed on the PC's own disk (named cloak-root-<id>, see installer_core.py) is never
# confused with it. Raspberry Pi images are written straight to their card or SSD.
case "$BOARD" in pc) RL=cloak-live-root BL=cloak-live-boot ;; *) RL=cloak-root BL=cloak-boot ;; esac
CMDLINE="root=PARTLABEL=$RL rw rootwait quiet splash loglevel=3 vt.global_cursor_default=0"

# Grow the root partition and filesystem to fill the disk on first boot
mkdir -p "$ROOT/etc/repart.d"
printf '[Partition]\nType=root\nLabel=%s\nGrowFileSystem=yes\n' "$RL" > "$ROOT/etc/repart.d/50-root.conf"

case "$BOARD" in
  pc)
    printf 'PARTLABEL=%s / ext4 defaults,x-systemd.growfs 0 1\nPARTLABEL=%s /boot/efi vfat umask=0077 0 2\n' "$RL" "$BL" > "$ROOT/etc/fstab"
    mkdir -p "$ROOT/boot/efi" "$ROOT/etc/kernel"
    echo "$CMDLINE" > "$ROOT/etc/kernel/cmdline"
    # systemd-boot, without touching this build machine's own EFI variables. While the
    # image is being built, /boot/efi is a plain folder (make-disk.sh turns it into the
    # FAT boot partition), so bootctl and kernel-install are told not to insist on one.
    export SYSTEMD_RELAX_ESP_CHECKS=1
    chroot "$ROOT" env SYSTEMD_RELAX_ESP_CHECKS=1 bootctl install --no-variables --esp-path=/boot/efi --make-entry-directory=yes --graceful
    printf 'timeout 0\nconsole-mode keep\neditor no\n' > "$ROOT/boot/efi/loader/loader.conf"
    for k in "$ROOT"/boot/vmlinuz-*; do
      v=${k##*/vmlinuz-}
      chroot "$ROOT" env SYSTEMD_RELAX_ESP_CHECKS=1 BOOT_ROOT=/boot/efi kernel-install add "$v" "/boot/vmlinuz-$v" "/boot/initrd.img-$v"
    done
    ;;
  rpi5)
    printf 'PARTLABEL=cloak-root / ext4 defaults,x-systemd.growfs 0 1\nPARTLABEL=cloak-boot /boot/firmware vfat defaults 0 2\n' > "$ROOT/etc/fstab"
    mkdir -p "$ROOT/boot/firmware"
    echo "$CMDLINE console=tty3" > "$ROOT/boot/firmware/cmdline.txt"
    cp "$(dirname "$0")/../boards/rpi5/config.txt" "$ROOT/boot/firmware/config.txt"
    # The Raspberry Pi kernel package's hooks copy kernel_2712.img, DTBs and overlays
    # into /boot/firmware; run them again now that cmdline and config are in place.
    for v in $(ls "$ROOT/lib/modules"); do
      chroot "$ROOT" run-parts --arg="$v" --arg="/boot/vmlinuz-$v" /etc/kernel/postinst.d || true
    done
    ;;
  *) echo "unknown board $BOARD (pc or rpi5)" >&2; exit 2 ;;
esac
