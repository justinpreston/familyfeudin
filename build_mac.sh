#!/bin/bash
# Builds the launcher app "dist/Family Feudin.app" plus dist/FamilyFeudin-Mac.zip (no Python needed on the target Mac).
# Usage (Terminal, from this folder):  ./build_mac.sh
# Mac counterpart of build_windows.ps1. Set PYTHON to choose the interpreter; a python.org
# "universal2" Python gives an app that runs on both Apple Silicon and Intel Macs.
set -euo pipefail
cd "$(dirname "$0")"
PYTHON="${PYTHON:-python3}"
APP="Family Feudin"

if [ ! -d .build-venv ]; then "$PYTHON" -m venv .build-venv; fi
.build-venv/bin/python -m pip install --quiet --upgrade pyinstaller pillow

.build-venv/bin/python -m unittest discover -s tests

# Universal (Apple Silicon + Intel) when this Python supports it, otherwise this Mac's own chip.
ARCH=$(.build-venv/bin/python -c 'import sysconfig; print("universal2" if "universal2" in sysconfig.get_platform() else "")')

rm -rf build "dist/$APP.app" dist/FamilyFeudin-Mac.zip
.build-venv/bin/pyinstaller --noconfirm --clean --onedir --windowed \
    --name "$APP" \
    --osx-bundle-identifier com.justinpreston.familyfeudin \
    ${ARCH:+--target-arch "$ARCH"} \
    --icon public/icon.png \
    --add-data "public:public" \
    --add-data "data/answer_key.json:data" \
    launcher.py

# ditto keeps the app's internal symlinks and signature intact (plain zip can break them).
ditto -c -k --sequesterRsrc --keepParent "dist/$APP.app" dist/FamilyFeudin-Mac.zip
echo
echo "Built: $(pwd)/dist/$APP.app  ($(lipo -archs "dist/$APP.app/Contents/MacOS/$APP"))"
echo "Share: $(pwd)/dist/FamilyFeudin-Mac.zip"
