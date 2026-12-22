#!/bin/sh
# Turn a root filesystem tarball from build.sh into a disk image you can flash.
#
#   sudo os/image/make-disk.sh pc   cloak-amd64.tar  cloak-os-pc.img
#   sudo os/image/make-disk.sh rpi5 cloak-arm64.tar  cloak-os-rpi5.img
#
# Then flash it with Raspberry Pi Imager or balenaEtcher ("Use custom"), or dd.
# The image is as small as its contents; CLOAK grows it to fill the disk on first boot.
# Needs: systemd-repart (systemd 255+), mkfs.ext4, mkfs.vfat (dosfstools), mcopy (mtools).
set -eu
BOARD=${1:?board: pc or rpi5}
TAR=${2:?root filesystem tarball from build.sh}
OUT=${3:?output .img}
HERE=$(cd "$(dirname "$0")" && pwd)
[ -d "$HERE/repart/$BOARD" ] || { echo "unknown board $BOARD" >&2; exit 2; }
[ "$(id -u)" = 0 ] || { echo "Run with sudo (file ownership in the image must be kept)" >&2; exit 1; }
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
tar -xpf "$TAR" -C "$WORK" --numeric-owner
rm -f "$OUT"
systemd-repart --empty=create --size=auto --dry-run=no --definitions="$HERE/repart/$BOARD" \
  --copy-source="$WORK" --seed=random "$OUT"
echo "Made $OUT ($(du -h "$OUT" | cut -f1)). Compress for download: xz -T0 -6 $OUT"
