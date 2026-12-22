#!/bin/sh
# Install Google Chrome on a CLOAK device (needed for Spotify and Apple Music, whose
# web players require Chrome's Widevine component; also used for YouTube and browsing).
#
#   sudo os/apps/install-chrome.sh
#
# Uses Google's signed apt repository, so Chrome then updates with the rest of the
# system. Google's ARM64 Linux build appeared in 2026 and its download page may still
# offer the x86 package; if the repository has no arm64 build yet, this falls back to
# Google's direct arm64 .deb over HTTPS (no repository signature, so it says so).
# Status: written for Milestone 1, NOT YET RUN on a device.
set -eu
ARCH=$(dpkg --print-architecture)
KEY=/usr/share/keyrings/google-chrome.gpg
echo "==> Google signing key"
curl -fsSL https://dl.google.com/linux/linux_signing_key.pub | gpg --dearmor --yes -o "$KEY"
echo "deb [arch=$ARCH signed-by=$KEY] https://dl.google.com/linux/chrome/deb/ stable main" > /etc/apt/sources.list.d/google-chrome.list
apt-get update
if apt-cache policy google-chrome-stable | grep -q "Candidate: [0-9]"; then
    apt-get install -y google-chrome-stable
else
    echo "==> Google's repository has no $ARCH build yet; using the direct download"
    rm -f /etc/apt/sources.list.d/google-chrome.list
    tmp=$(mktemp -d)
    curl -fL -o "$tmp/chrome.deb" "https://dl.google.com/linux/direct/google-chrome-stable_current_${ARCH}.deb"
    apt-get install -y "$tmp/chrome.deb"
    rm -rf "$tmp"
    echo "NOTE: installed without repository signature checks; re-run this script later to switch to the repository."
fi
google-chrome-stable --version
echo "Done. Spotify, Apple Music and YouTube can now open from CLOAK's Media screen."
