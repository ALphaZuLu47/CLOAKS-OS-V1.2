#!/bin/sh
# Install CLOAK's on-device AI: llama.cpp's llama-server plus one open-weight model.
#
#   Apps › Get more apps › On-device AI, or: sudo /usr/lib/cloak/local-ai/install.sh [qwen3-1.7b|qwen3-4b]
#
# Run it on the CLOAK device itself (best: compiles for its exact CPU), or from
# os/image/build.sh --with-local-ai. Needs internet once, for the source and the
# model; after that the assistant works with no internet at all.
#
# Status: written for Milestone 1 and NOT YET RUN end to end. See DEVELOPMENT_STATUS.md.
set -eu
MODEL=${1:-qwen3-1.7b}
LLAMA_TAG=${CLOAK_LLAMA_TAG:-b13527}        # pinned llama.cpp release; bump deliberately
ROOT=${CLOAK_ROOT:-}                         # set by the image build to install into a chroot
HERE=$(cd "$(dirname "$0")" && pwd)
SRC=$ROOT/usr/local/src/llama.cpp
LIB=$ROOT/usr/lib/cloak-llm
DATA=$ROOT/var/lib/cloak-llm/models

line=$(grep -v '^#' "$HERE/models.txt" | awk -v m="$MODEL" '$1 == m')
[ -n "$line" ] || { echo "Unknown model '$MODEL'. Choose from:"; grep -v '^#' "$HERE/models.txt" | awk '{print "  " $1}'; exit 2; }
set -- $line
FILE=$2 SIZE=$3 SHA=$4 URL=$5

run() { if [ -n "$ROOT" ]; then chroot "$ROOT" "$@"; else "$@"; fi; }

echo "==> Build tools"
run apt-get install -y --no-install-recommends build-essential cmake git ca-certificates curl

echo "==> llama.cpp $LLAMA_TAG"
if [ ! -d "$SRC/.git" ]; then
    git clone --depth 1 --branch "$LLAMA_TAG" https://github.com/ggml-org/llama.cpp "$SRC"
fi
# Building on the device tunes for its CPU (Cortex-A76 on a Pi 5). An image build
# can't know the target CPU, so it builds portable code unless told otherwise.
NATIVE=${CLOAK_LLAMA_NATIVE:-$([ -z "$ROOT" ] && echo ON || echo OFF)}
run cmake -S /usr/local/src/llama.cpp -B /usr/local/src/llama.cpp/build -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE="$NATIVE" -DLLAMA_CURL=OFF \
    -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_SERVER=ON
run cmake --build /usr/local/src/llama.cpp/build --target llama-server -j "$(nproc)"
install -D -m 0755 "$SRC/build/bin/llama-server" "$LIB/llama-server"
rm -rf "$SRC/build"      # about 1 GB of working files

echo "==> Model $MODEL ($(( SIZE / 1048576 )) MB)"
mkdir -p "$DATA"
if [ ! -f "$DATA/$FILE" ] || ! echo "$SHA  $DATA/$FILE" | sha256sum -c --status; then
    curl -fL --retry 3 -o "$DATA/$FILE.part" "$URL"
    echo "$SHA  $DATA/$FILE.part" | sha256sum -c -        # refuse a corrupted or tampered download
    mv "$DATA/$FILE.part" "$DATA/$FILE"
fi
ln -sfn "$FILE" "$DATA/model.gguf"

echo "==> Service"
# Leave a processor free for the screen
THREADS=4
if [ -z "$ROOT" ]; then
    n=$(nproc)
    THREADS=$(( n > 8 ? 8 : n > 2 ? n - 1 : n ))
fi
mkdir -p "$ROOT/etc/cloak"
cat > "$ROOT/etc/cloak/llm.env" <<ENV
CLOAK_LLM_ALIAS=$MODEL
CLOAK_LLM_CTX=8192
CLOAK_LLM_THREADS=$THREADS
ENV
run systemd-sysusers
run chown -R cloak-llm:cloak-llm /var/lib/cloak-llm
run systemctl enable cloak-llm.service
if [ -z "$ROOT" ]; then systemctl restart cloak-llm.service; fi

cat <<MSG

On-device AI installed ($MODEL). To use it:
  Settings › Assistant › "On this device"
It answers at http://127.0.0.1:8471/v1 and never leaves the device.
MSG
