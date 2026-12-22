#!/bin/sh
# Reach CLOAK's phone app from anywhere through Tailscale (a private network between
# your own devices). No domain needed, but every phone needs the Tailscale app.
#
#   sudo os/remote-access/setup-tailscale.sh
#
# Turn on "HTTPS certificates" in the Tailscale admin console (DNS page) first: phone
# notifications need https. CLOAK finds its Tailscale address by itself, so there is
# nothing to type in Settings › Phones.
#
# Status: written for Milestone 1, NOT YET RUN on hardware.
set -eu
[ "$(id -u)" = 0 ] || { echo "Run with sudo" >&2; exit 1; }
if ! command -v tailscale >/dev/null; then
    . /etc/os-release
    install -d -m 0755 /usr/share/keyrings
    curl -fsSL "https://pkgs.tailscale.com/stable/debian/$VERSION_CODENAME.noarmor.gpg" -o /usr/share/keyrings/tailscale-archive-keyring.gpg
    curl -fsSL "https://pkgs.tailscale.com/stable/debian/$VERSION_CODENAME.tailscale-keyring.list" -o /etc/apt/sources.list.d/tailscale.list
    apt-get update && apt-get install -y tailscale
fi
systemctl enable --now tailscaled
tailscale status >/dev/null 2>&1 || { echo "A sign-in link follows. Open it and add CLOAK to your tailnet."; tailscale up --hostname=cloak; }
# Publish only the phone server, inside your tailnet only (serve, not funnel)
tailscale serve --bg --https=443 http://127.0.0.1:8472
NAME=$(tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')
echo
echo "Done. Phones with the Tailscale app, signed in to the same account, reach CLOAK at https://$NAME"
