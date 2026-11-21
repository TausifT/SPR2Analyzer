#!/bin/bash
# SPR2 Analyzer launcher for macOS (runs from this folder). Double-click it, or run it with a
# .spr2 file as argument. The first run sets up a private Python environment.
APPDIR="$(cd "$(dirname "$0")/.." && pwd)"   # app folder (this script is in its "mac" folder)
VENV="$HOME/Library/Application Support/SPR2Analyzer/venv"
source "$APPDIR/mac/packaging/findpy.sh"

if [ ! -x "$VENV/bin/python" ]; then
  echo "First run: setting up the SPR2 Analyzer Python environment in"
  echo "  $VENV"
  echo "This downloads about 150 MB and takes a few minutes."
  if ! find_python; then
    echo "No compatible Python (3.9 to 3.13) was found."
    echo "Install Python 3.12 from https://www.python.org/downloads/ (or: brew install python@3.12) and run this again."
    read -n1 -rp "Press a key to close." ; exit 1
  fi
  echo "Using Python: $PY"
  mkdir -p "$(dirname "$VENV")"
  "$PY" -m venv "$VENV" || exit 1
  "$VENV/bin/python" -m pip install --upgrade pip
  if ! "$VENV/bin/python" -m pip install -r "$APPDIR/requirements.txt"; then
    echo "Package installation failed. Check the internet connection and run this again."
    rm -rf "$VENV"; read -n1 -rp "Press a key to close."; exit 1
  fi
  echo "Setup complete."
fi
cd "$APPDIR"
nohup "$VENV/bin/python" -m spr2analyzer "$@" >/dev/null 2>&1 &
# Close the Terminal window that Finder opened for this script.
[ -t 1 ] && osascript -e 'tell application "Terminal" to close (every window whose name contains "SPR2Analyzer.command")' >/dev/null 2>&1 &
exit 0
