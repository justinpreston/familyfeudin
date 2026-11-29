#!/bin/bash
# Double-click to start Sasha's Family Is Feuding on the Mac.
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is not installed. Get it from https://www.python.org/downloads/macos/"
  read -r -p "Press Return to close..."; exit 1
fi
( sleep 1.5; open "http://localhost:8765/setup" ) &
python3 server.py "$@"
echo
read -r -p "Game server stopped. Press Return to close this window..."
