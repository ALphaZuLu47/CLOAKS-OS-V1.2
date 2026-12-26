#!/bin/sh
# Build a CLOAK OS root filesystem with mmdebstrap.
#
#   os/image/build.sh amd64|arm64 OUTPUT.tar [--no-desktop] [--with-local-ai[=MODEL]] [--with-smart-home]
#
# Produces a root filesystem tarball. Turning it into a bootable disk image is
# os/image/make-disk.sh (Milestone 2 adds signed A/B images with RAUC).
# arm64 can be built on an x86-64 host with qemu-user-static + binfmt_misc.
set -eu
ARCH=${1:?arch: amd64 or arm64}
OUT=${2:?output tarball}
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
SUITE=trixie
MIRROR=${CLOAK_MIRROR:-http://deb.debian.org/debian}

pkgs() { grep -v '^#' "$1" | tr -s ' \n' ','; }
INCLUDE="$(pkgs "$HERE/packages/common.txt")$(pkgs "$HERE/packages/hardware.txt")"
EXTRA_SOURCES=""
case "$ARCH" in amd64) BOARD=pc ;; arm64) BOARD=rpi5 ;; esac
case "$ARCH" in
  amd64) INCLUDE="$INCLUDE$(pkgs "$HERE/packages/amd64.txt")" ;;
  arm64)
    # Raspberry Pi's kernel and firmware come from archive.raspberrypi.com. Its signing key
    # is os/boards/rpi5/raspberrypi-archive-keyring.asc, fingerprint
    # CF8A 1AF5 02A2 AA2D 763B AE7E 82B1 2992 7FA3 303E ("Raspberry Pi Archive Signing Key").
    INCLUDE="$INCLUDE$(pkgs "$HERE/packages/arm64.txt")"
    RPI_KEY="$REPO/os/boards/rpi5/raspberrypi-archive-keyring.asc"
    EXTRA_SOURCES="deb http://archive.raspberrypi.com/debian $SUITE main"
    ;;
  *) echo "unknown arch $ARCH" >&2; exit 2 ;;
esac
LOCAL_AI=""
SMART_HOME=""
for opt in "${3:-}" "${4:-}" "${5:-}"; do
  case "$opt" in
    --no-desktop) INCLUDE=$(echo "$INCLUDE" | sed -E 's/(labwc|waybar|fuzzel|swaybg|foot|chromium|pcmanfm-qt|xwayland|flatpak),//g') ;;
    --with-local-ai) LOCAL_AI=qwen3-1.7b ;;
    --with-local-ai=*) LOCAL_AI=${opt#--with-local-ai=} ;;
    --with-smart-home) SMART_HOME=1 ;;
  esac
done

KEYRING=${CLOAK_KEYRING:-/usr/share/keyrings/debian-archive-keyring.gpg}
[ -f "$KEYRING" ] || { echo "Install debian-archive-keyring (needed to verify the archive)" >&2; exit 1; }
# One folder holding every key the build trusts. (mmdebstrap only honours a single
# --keyring file, so Debian's and Raspberry Pi's keys go into one folder together.)
KEYDIR=$(mktemp -d)
trap 'rm -rf "$KEYDIR"' EXIT
chmod 755 "$KEYDIR"   # apt checks signatures as its own restricted user, which must read these
cp "$KEYRING" "$KEYDIR/debian-archive-keyring.gpg"
[ -n "${RPI_KEY:-}" ] && cp "$RPI_KEY" "$KEYDIR/raspberrypi-archive-keyring.asc"
chmod 644 "$KEYDIR"/*
set -- --arch="$ARCH" --variant=important --keyring="$KEYDIR" --components=main,contrib,non-free-firmware \
  --include="$INCLUDE" \
  --customize-hook="sh $HERE/customize.sh \"\$1\" $REPO" \
  --customize-hook="sh $HERE/board.sh \"\$1\" $BOARD" \
  --customize-hook="[ -z '$LOCAL_AI' ] || CLOAK_ROOT=\"\$1\" sh $REPO/os/overlay/usr/lib/cloak/local-ai/install.sh $LOCAL_AI" \
  --customize-hook="[ -z '$SMART_HOME' ] || CLOAK_ROOT=\"\$1\" sh $REPO/os/smart-home/install-smart-home.sh"
if [ -n "$EXTRA_SOURCES" ]; then
  # trusted while building (--keyring) and afterwards on the device (trusted.gpg.d)
  set -- "$@" \
    --setup-hook="mkdir -p \"\$1\"/etc/apt/trusted.gpg.d && cp '$RPI_KEY' \"\$1\"/etc/apt/trusted.gpg.d/raspberrypi-archive-keyring.asc" \
    --setup-hook="echo '$EXTRA_SOURCES' > \"\$1\"/etc/apt/sources.list.d/raspberrypi.list"
fi

mmdebstrap "$@" "$SUITE" "$OUT" "deb $MIRROR $SUITE main contrib non-free-firmware" \
  "deb $MIRROR $SUITE-updates main contrib non-free-firmware" \
  "deb http://security.debian.org/debian-security $SUITE-security main contrib non-free-firmware"
echo "Built $OUT"
