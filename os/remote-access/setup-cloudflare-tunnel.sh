#!/bin/sh
# Reach CLOAK's phone app from anywhere (mobile data included) through a Cloudflare Tunnel.
#
#   sudo os/remote-access/setup-cloudflare-tunnel.sh cloak.yourdomain.com
#
# Needs: a free Cloudflare account and a domain whose DNS Cloudflare manages.
# What it does:
#   * installs cloudflared from Cloudflare's signed apt repository
#   * signs this tunnel in to your Cloudflare account (you approve it in a browser)
#   * creates a tunnel named "cloak" that forwards ONLY to the phone server
#     (127.0.0.1:8472: tasks, alerts, home controls, push). The main CLOAK API,
#     settings and door unlocking are never reachable through it.
#   * the tunnel connects outwards, so no port is opened on your router
#
# Status: written for Milestone 1, NOT YET RUN on hardware.
set -eu
HOST=${1:?usage: setup-cloudflare-tunnel.sh cloak.yourdomain.com}
case "$HOST" in *.*) ;; *) echo "Give the full address, e.g. cloak.yourdomain.com" >&2; exit 2 ;; esac
[ "$(id -u)" = 0 ] || { echo "Run with sudo" >&2; exit 1; }

if ! command -v cloudflared >/dev/null; then
    install -d -m 0755 /usr/share/keyrings
    curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg -o /usr/share/keyrings/cloudflare-main.gpg
    echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main" \
        > /etc/apt/sources.list.d/cloudflared.list
    apt-get update && apt-get install -y cloudflared
fi

ETC=/etc/cloudflared
install -d -m 0750 "$ETC"
if [ ! -f "$ETC/cert.pem" ]; then
    echo "A browser link follows. Open it on any device, sign in to Cloudflare and pick your domain."
    TUNNEL_ORIGIN_CERT="$ETC/cert.pem" cloudflared tunnel login
    [ -f "$HOME/.cloudflared/cert.pem" ] && mv "$HOME/.cloudflared/cert.pem" "$ETC/cert.pem"
fi
export TUNNEL_ORIGIN_CERT="$ETC/cert.pem"
cloudflared tunnel list | grep -q ' cloak ' || cloudflared tunnel create --credentials-file "$ETC/cloak.json" cloak
ID=$(cloudflared tunnel list | awk '$2 == "cloak" {print $1}')
cat > "$ETC/config.yml" <<CFG
# Written by CLOAK. Only the phone server is published.
tunnel: $ID
credentials-file: $ETC/cloak.json
ingress:
  - hostname: $HOST
    service: http://127.0.0.1:8472
  - service: http_status:404
CFG
cloudflared tunnel route dns cloak "$HOST"
cloudflared service install 2>/dev/null || true
systemctl enable --now cloudflared

echo
echo "Done. Phones can now reach CLOAK at https://$HOST"
echo "On CLOAK, open Settings › Phones, type https://$HOST in the address box and tap Save address."
