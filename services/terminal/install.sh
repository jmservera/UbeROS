#!/usr/bin/env bash
set -euo pipefail

case "$1" in
    amd64) arch=x86_64 ;;
    arm64) arch=aarch64 ;;
    *) echo "Unsupported TARGETARCH: $1" >&2; exit 1 ;;
esac

apt-get update
apt-get install -y --no-install-recommends tmux wget ca-certificates
wget -qO /usr/local/bin/ttyd \
    "https://github.com/tsl0922/ttyd/releases/download/$2/ttyd.${arch}"
chmod +x /usr/local/bin/ttyd
ttyd --version
find /var/lib/apt/lists -maxdepth 1 -type f -delete
