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
    devices=(/dev/serial/by-id/usb-PowerSpec_Ultra_Laser_GRBL_*-if00)
    if (( ${#devices[@]} == 0 )); then
        devices=(/dev/serial/by-id/usb-STMicroelectronics_STM32_Virtual_ComPort_*-if00)
    fi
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
owner=${SUDO_USER:?Run this installer with sudo as the machine user}
home=$(getent passwd "$owner" | cut -d: -f6)
[[ $home =~ ^/[a-zA-Z0-9_./-]+$ ]] || exit 1
cfg="$home/powerspec_data/config/machine.cfg"
# Create and validate as the user. Never overwrite an edited profile.
sudo -u "$owner" mkdir -p "$(dirname "$cfg")"
if ! sudo -u "$owner" test -e "$cfg"; then
    sudo -u "$owner" bash -c 'set -C; cat > "$1"' _ "$cfg" < machine.cfg
fi
sudo -u "$owner" python3 powerspec.py check-config "$cfg" >/dev/null
echo "Machine profile: $cfg"
install -d /etc/systemd/system/powerspec.service.d
printf '[Service]\nLoadCredential=machine.cfg:%s\nEnvironment=POWERSPEC_CONFIG=%%d/machine.cfg\n' "$cfg" \
    > /etc/systemd/system/powerspec.service.d/machine.conf
install -Dm644 powerspec_machine.py /usr/local/bin/powerspec_machine.py
install -Dm755 powerspec.py /usr/local/bin/powerspec
install -Dm644 powerspec.service /etc/systemd/system/powerspec.service
install -d /etc/default
printf 'DEVICE=%s\n' "$device" > /etc/default/powerspec.tmp
mv /etc/default/powerspec.tmp /etc/default/powerspec
systemctl daemon-reload
systemctl enable powerspec.service
echo "Installed PowerSpec USB controller 1.2 for $device"
systemctl restart powerspec.service
systemctl is-active powerspec.service
echo "Checking board identity and first status report on $device"
for attempt in {1..32}; do
    if result=$(/usr/local/bin/powerspec status 2>/dev/null) &&
       python3 -c 'import json,sys; s=json.load(sys.stdin); sys.exit(0 if s.get("connected") and s.get("state") else 1)' <<<"$result"; then
        echo "$result"
        exit 0
    fi
    sleep 0.2
done
echo "Service installed, but board did not confirm readiness." >&2
/usr/local/bin/powerspec status || true
journalctl -u powerspec.service -n 8 --no-pager || true
exit 1
