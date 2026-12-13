#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# -gt 1 || ( $# == 1 && $1 != --screen ) ]]; then
    echo "Usage: ./ui/install.sh [--screen]" >&2
    exit 2
fi
if [[ ${1:-} == --screen && $EUID == 0 ]]; then
    echo "Run as the Pi desktop user without sudo" >&2
    exit 1
fi
sudo apt-get update
sudo apt-get install -y openssh-client ffmpeg build-essential cmake qt6-base-dev qt6-declarative-dev libqt6sql6-sqlite \
    qt6-qpa-plugins qml6-module-qtquick qml6-module-qtquick-window \
    qml6-module-qtquick-controls qml6-module-qtquick-templates \
    qml6-module-qtquick-layouts qml6-module-qtqml-workerscript
screen=OFF
if [[ ${1:-} == --screen ]]; then screen=ON; fi
cmake -S ui -B build/ui -DCMAKE_BUILD_TYPE=Release -DPOWERSPEC_SCREEN="$screen"
cmake --build build/ui -j2
sudo cmake --install build/ui --prefix /usr/local

if [[ ${1:-} == --screen ]]; then
    sudo apt-get install -y cage wayvnc wlr-randr qt6-wayland python3-pil
    sudo systemctl daemon-reload
    unit="powerspec-screen@$(id -un).service"
    cmp screen/bridge.py /usr/local/lib/powerspec-screen/bridge.py
    cmp screen/session.sh /usr/local/lib/powerspec-screen/session.sh
    cmp screen/powerspec-screen@.service /usr/local/lib/systemd/system/powerspec-screen@.service
    /usr/bin/python3 screen/retire-legacy.py
    sudo systemctl stop "$unit"
    sudo systemctl reset-failed "$unit" 2>/dev/null || true
    sudo systemctl enable "$unit"
    sudo systemctl restart "$unit"
    echo "Touchscreen startup enabled. Check logs with journalctl -u $unit -b"
fi
