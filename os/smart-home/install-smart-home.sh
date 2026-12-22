#!/bin/sh
# Install the radio services CLOAK HOME talks to:
#   Node.js 24 (NodeSource; Debian 13's Node 20 is too old for current Zigbee2MQTT)
#   Zigbee2MQTT         - USB Zigbee adapters
#   Z-Wave JS Server    - USB Z-Wave sticks
#   matter.js server    - Matter over Wi-Fi/Ethernet/Thread (OHF Matter Server, WebSocket API on :5580)
# Mosquitto and BlueZ come from Debian and are in the base image already.
#
#   sudo os/smart-home/install-smart-home.sh
#
# Run on the device, or from os/image/build.sh --with-smart-home. Needs internet once.
# Status: written, NOT YET RUN end to end. See DEVELOPMENT_STATUS.md.
set -eu
ROOT=${CLOAK_ROOT:-}
Z2M_TAG=${CLOAK_Z2M_TAG:-2.14.3}                    # pinned; bump deliberately
ZWAVE_SERVER=${CLOAK_ZWAVE_SERVER:-@zwave-js/server@3}
MATTER_SERVER=${CLOAK_MATTER_SERVER:-matter-server@1}
OPT=/opt/cloak-smarthome
run() { if [ -n "$ROOT" ]; then chroot "$ROOT" "$@"; else "$@"; fi; }

echo "==> Node.js 24 from NodeSource"
if ! run node --version 2>/dev/null | grep -qE '^v(24|26)\.'; then
    run apt-get install -y --no-install-recommends ca-certificates curl gnupg
    install -d -m 0755 "$ROOT/etc/apt/keyrings"
    curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | gpg --dearmor -o "$ROOT/etc/apt/keyrings/nodesource.gpg"
    echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_24.x nodistro main" \
        > "$ROOT/etc/apt/sources.list.d/nodesource.list"
    printf 'Package: nodejs\nPin: origin deb.nodesource.com\nPin-Priority: 1001\n' > "$ROOT/etc/apt/preferences.d/nodesource"
    run apt-get update
    run apt-get install -y nodejs git make g++
fi
run corepack enable 2>/dev/null || run npm install -g pnpm

echo "==> Zigbee2MQTT $Z2M_TAG"
if [ ! -d "$ROOT$OPT/zigbee2mqtt/.git" ]; then
    git clone --depth 1 --branch "$Z2M_TAG" https://github.com/Koenkk/zigbee2mqtt.git "$ROOT$OPT/zigbee2mqtt"
fi
run sh -c "cd $OPT/zigbee2mqtt && pnpm install --frozen-lockfile && pnpm run build"

echo "==> Z-Wave JS Server and Matter server"
mkdir -p "$ROOT$OPT/node"
run sh -c "cd $OPT/node && [ -f package.json ] || npm init -y >/dev/null; npm install --omit=dev $ZWAVE_SERVER $MATTER_SERVER"
run sh -c "cd $OPT/node && npm ls --depth=0" > "$ROOT$OPT/VERSIONS.txt" || true

echo "==> Services"
run systemd-sysusers
run install -d -o cloak-radio -g cloak-radio -m 0750 /var/lib/cloak-radio
run systemctl enable cloak-matter.service cloak-zigbee.service cloak-zwave.service mosquitto.service
echo "Done. Matter starts now; Zigbee and Z-Wave start when their USB stick is plugged in."
