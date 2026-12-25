#!/bin/sh
# mmdebstrap customize hook: install CLOAK into the root filesystem at $1.
set -eu
ROOT=$1
REPO=$2

# Files: overlay, then CLOAK itself as the first release in /opt/cloak.
# Updates add releases/<version> next to it and move the "current" link (docs/UPDATES.md),
# so the image never has to be rebuilt to change CLOAK.
VERSION=${CLOAK_VERSION:-0.1.0}
cp -a "$REPO/os/overlay/." "$ROOT/"
REL="$ROOT/opt/cloak/releases/$VERSION"
mkdir -p "$REL/python" "$REL/shell" "$ROOT/usr/share/doc/cloak" "$ROOT/usr/lib/cloak/updater" "$ROOT/etc/cloak/update-keys"
cp -a "$REPO/services/cloak" "$REL/python/"
echo "$VERSION" > "$REL/python/cloak/VERSION"
find "$REL/python" -name __pycache__ -prune -exec rm -rf {} +
cp -a "$REPO/shell/Main.qml" "$REPO/shell/design" "$REPO/shell/client" "$REPO/shell/ui" "$REPO/shell/icons" "$REPO/shell/fonts" "$REPO/shell/brand" "$REL/shell/"
ln -sfn "releases/$VERSION" "$ROOT/opt/cloak/current"
# The installer runs from outside the releases, so a broken release can't break updating
cp "$REPO/services/cloak/update_core.py" "$REPO/services/cloak/installer_core.py" "$ROOT/usr/lib/cloak/updater/"
# Which signing keys this device trusts (yours: tools/cloak-release.py keygen, then os/keys/)
if ls "$REPO"/os/keys/*.pub >/dev/null 2>&1; then
    cp "$REPO"/os/keys/*.pub "$ROOT/etc/cloak/update-keys/"
else
    echo "WARNING: no update keys in os/keys/, so this image can't accept updates" >&2
fi
cp "$REPO"/docs/UPDATES.md "$REPO"/docs/INSTALL.md "$REPO"/docs/HARDWARE.md "$ROOT/usr/share/doc/cloak/" 2>/dev/null || true

# Startup check: build cloakd's API with the image's own Python packages, exactly as
# cloakd.service does. A missing or wrong package (as with Debian's "multipart" vs
# "python-multipart") fails the build here instead of hanging the device on its logo.
chroot "$ROOT" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/tmp \
    CLOAK_DATA_DIR=/tmp/cloak-check CLOAK_SESSION_DIR=/tmp/cloak-check/session \
    PYTHONPATH=/opt/cloak/current/python python3 -c "
from cloak.app import create_app
from cloak.common.config import Config
from cloak.modules.phones import create_companion_app
app = create_app(Config.from_env()); create_companion_app(app.state.core)
print('cloakd startup check passed:', len(app.routes), 'routes')" \
    || { echo "ERROR: cloakd cannot start in this image (see the error above)" >&2; exit 1; }
rm -rf "$ROOT/tmp/cloak-check"

# Identity of the device
echo cloak > "$ROOT/etc/hostname"
printf '127.0.0.1\tlocalhost\n127.0.1.1\tcloak\n::1\tlocalhost ip6-localhost ip6-loopback\n' > "$ROOT/etc/hosts"
echo "en_US.UTF-8 UTF-8" > "$ROOT/etc/locale.gen"
chroot "$ROOT" locale-gen >/dev/null
echo 'LANG=en_US.UTF-8' > "$ROOT/etc/default/locale"

# Service user, runtime dirs, services
chroot "$ROOT" systemd-sysusers
# Boot splash: the CLOAK OS logo (os/overlay/usr/share/plymouth/themes/cloak)
chroot "$ROOT" plymouth-set-default-theme cloak 2>/dev/null || echo "plymouth theme not set (plymouth missing?)"
chroot "$ROOT" systemctl enable cloak-bootlog.timer cloakd.service cloak-session.service cloak-updater.path cloak-installer.path nftables.service NetworkManager.service systemd-timesyncd.service
chroot "$ROOT" systemctl set-default graphical.target
chroot "$ROOT" systemctl mask getty@tty1.service
# The cloak user's PipeWire must run without anyone logging in on a terminal
mkdir -p "$ROOT/var/lib/systemd/linger" && touch "$ROOT/var/lib/systemd/linger/cloak"

# No root password and no SSH in a release image. A developer image adds them explicitly.
chroot "$ROOT" passwd -l root >/dev/null
echo "CLOAK OS image $VERSION ($(date -u +%Y-%m-%d))" > "$ROOT/etc/cloak-release"
