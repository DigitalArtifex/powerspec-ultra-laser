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
cmake -S ui -B build/ui -DCMAKE_BUILD_TYPE=Release
cmake --build build/ui -j2
sudo cmake --install build/ui --prefix /usr/local

if [[ ${1:-} == --screen ]]; then
    sudo apt-get install -y cage wayvnc wlr-randr qt6-wayland python3-pil
    sudo systemctl daemon-reload
    unit="powerspec-screen@$(id -un).service"
    # Only migrate the PowerSpec KlipperScreen override for this account.
    old=KlipperScreen.service
    old_user=$(systemctl show "$old" -p User --value 2>/dev/null || true)
    old_exec=$(systemctl show "$old" -p ExecStart --value 2>/dev/null || true)
    if [[ $old_user == "$(id -un)" && $old_exec == */tools/powerspec-screen.sh* ]]; then
        echo "Retiring the previous PowerSpec screen ($old)"
        sudo systemctl disable --now "$old"
    fi
    sudo systemctl enable "$unit"
    sudo systemctl restart "$unit"
    echo "Touchscreen startup enabled. Check logs with journalctl -u $unit -b"
fi
