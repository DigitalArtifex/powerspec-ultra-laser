#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ $EUID != 0 ]]; then
    echo "Run sudo ./controller/install.sh /dev/serial/by-id/..." >&2
    exit 1
fi
if [[ $# == 1 ]]; then
    device=$1
else
    shopt -s nullglob
    devices=(/dev/serial/by-id/*)
    if [[ $# != 0 || ${#devices[@]} != 1 ]]; then
        echo "Specify one device: sudo ./controller/install.sh /dev/ttyACM0" >&2
        exit 1
    fi
    device=${devices[0]}
fi
if [[ ! $device =~ ^/dev/(ttyACM[0-9]+|serial/by-id/[a-zA-Z0-9_.:+-]+)$ || ! -c $device ]]; then
    echo "Invalid or disconnected serial device: $device" >&2
    exit 1
fi
getent group dialout >/dev/null
install -Dm755 powerspec.py /usr/local/bin/powerspec
install -Dm644 powerspec.service /etc/systemd/system/powerspec.service
install -d /etc/default
printf 'DEVICE=%s\n' "$device" > /etc/default/powerspec.tmp
mv /etc/default/powerspec.tmp /etc/default/powerspec
systemctl daemon-reload
systemctl enable powerspec.service
systemctl restart powerspec.service
systemctl is-active powerspec.service
echo "Device $device. Check board identity with powerspec status."
