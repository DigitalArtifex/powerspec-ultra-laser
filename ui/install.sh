#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
sudo apt-get update
sudo apt-get install -y ffmpeg build-essential cmake qt6-base-dev qt6-declarative-dev libqt6sql6-sqlite \
    qt6-qpa-plugins qml6-module-qtquick qml6-module-qtquick-window \
    qml6-module-qtquick-controls qml6-module-qtquick-templates \
    qml6-module-qtquick-layouts qml6-module-qtqml-workerscript
cmake -S ui -B build/ui -DCMAKE_BUILD_TYPE=Release
cmake --build build/ui -j2
sudo cmake --install build/ui --prefix /usr/local
