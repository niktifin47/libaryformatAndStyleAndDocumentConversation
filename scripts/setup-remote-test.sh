#!/usr/bin/env bash
set -euo pipefail

if [ "$EUID" -ne 0 ]; then
    echo "Run this dependency setup script with sudo." >&2
    exit 1
fi
if [ -d /run/initramfs/live ]; then
    echo "Install the VM to disk first; a live ISO cannot retain the test setup." >&2
    exit 1
fi

if command -v apt-get >/dev/null 2>&1; then
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-pip python3-venv nodejs npm git tar
elif command -v dnf >/dev/null 2>&1; then
    dnf install -y python3 python3-pip nodejs nodejs-npm git tar
elif command -v pacman >/dev/null 2>&1; then
    pacman -S --needed --noconfirm python python-pip nodejs npm git tar
else
    echo "Unsupported VM package manager" >&2
    exit 1
fi

python3 --version
node --version
npm --version
