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
# Troubleshooting choices in the PC boot menu: one that shows every start-up message instead
# of the logo, and one that also uses the simplest graphics (no GPU driver)
CMDLINE_MSG="root=PARTLABEL=$RL rw rootwait loglevel=6 systemd.show_status=1 plymouth.enable=0"
CMDLINE_SAFE="$CMDLINE_MSG nomodeset cloak.safe_graphics=1"

# Grow the root partition and filesystem to fill the disk on first boot
mkdir -p "$ROOT/etc/repart.d"
printf '[Partition]\nType=root\nLabel=%s\nGrowFileSystem=yes\n' "$RL" > "$ROOT/etc/repart.d/50-root.conf"

case "$BOARD" in
  pc)
    printf 'PARTLABEL=%s / ext4 defaults,x-systemd.growfs 0 1\nPARTLABEL=%s /boot/efi vfat umask=0077 0 2\n' "$RL" "$BL" > "$ROOT/etc/fstab"
    # A small partition Windows and Macs can open, where CLOAK writes its start-up report
    # (see /usr/lib/cloak/cloak-bootlog). Missing on installed systems, hence nofail.
    printf 'PARTLABEL=cloak-live-logs /var/lib/cloak-logs vfat umask=0022,nofail,x-systemd.device-timeout=5s 0 0\n' >> "$ROOT/etc/fstab"
    mkdir -p "$ROOT/var/lib/cloak-logs"
    mkdir -p "$ROOT/boot/efi" "$ROOT/etc/kernel"
    echo "$CMDLINE" > "$ROOT/etc/kernel/cmdline"
    # systemd-boot. bootctl and kernel-install refuse to run here, because /boot/efi is
    # only a folder until make-disk.sh turns it into the FAT boot partition, so their files
    # are put in place by hand, in the exact layout kernel-install uses. Later kernel
    # updates on the device then add and remove their own entries next to these.
    echo cloak > "$ROOT/etc/kernel/entry-token"
    printf 'layout=bls\n' > "$ROOT/etc/kernel/install.conf"
    SB="$ROOT/usr/lib/systemd/boot/efi/systemd-bootx64.efi"
    [ -f "$SB" ] || { echo "systemd-boot's EFI program is missing ($SB)" >&2; exit 1; }
    mkdir -p "$ROOT/boot/efi/EFI/systemd" "$ROOT/boot/efi/EFI/BOOT" "$ROOT/boot/efi/loader/entries"
    cp "$SB" "$ROOT/boot/efi/EFI/systemd/systemd-bootx64.efi"
    cp "$SB" "$ROOT/boot/efi/EFI/BOOT/BOOTX64.EFI"      # the fallback every UEFI PC looks for
    # The menu shows for 3 seconds so the troubleshooting choices can be picked
    printf 'timeout 3\nconsole-mode keep\neditor no\ndefault cloak-*\n' > "$ROOT/boot/efi/loader/loader.conf"
    echo type1 > "$ROOT/boot/efi/loader/entries.srel"     # Boot Loader Specification entries
    found=0
    for k in "$ROOT"/boot/vmlinuz-*; do
      [ -f "$k" ] || continue
      v=${k##*/vmlinuz-}
      d="$ROOT/boot/efi/cloak/$v"
      mkdir -p "$d"
      cp "$k" "$d/linux"
      [ -f "$ROOT/boot/initrd.img-$v" ] && cp "$ROOT/boot/initrd.img-$v" "$d/initrd.img-$v"
      {
        echo "title      CLOAK OS"
        echo "version    $v"
        echo "sort-key   cloak"
        echo "options    $CMDLINE"
        echo "linux      /cloak/$v/linux"
        [ -f "$d/initrd.img-$v" ] && echo "initrd     /cloak/$v/initrd.img-$v"
      } > "$ROOT/boot/efi/loader/entries/cloak-$v.conf"
      for alt in "messages|CLOAK OS (show start-up messages)|$CMDLINE_MSG" "safe|CLOAK OS (safe graphics)|$CMDLINE_SAFE"; do
        id=${alt%%|*}; rest=${alt#*|}; t=${rest%%|*}; o=${rest#*|}
        {
          echo "title      $t"
          echo "version    $v"
          echo "sort-key   zz-cloak-$id"
          echo "options    $o"
          echo "linux      /cloak/$v/linux"
          [ -f "$d/initrd.img-$v" ] && echo "initrd     /cloak/$v/initrd.img-$v"
        } > "$ROOT/boot/efi/loader/entries/zz-cloak-$id-$v.conf"
      done
      found=1
    done
    [ "$found" = 1 ] || { echo "no kernel found in /boot" >&2; exit 1; }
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
