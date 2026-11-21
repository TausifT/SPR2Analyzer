#!/bin/bash
# Double-click to build SPR2 Analyzer.app and install it in ~/Applications (no admin rights).
# Afterwards .spr2 files open in the app from Finder.
cd "$(dirname "$0")/.."
set -e
bash mac/packaging/build_app.sh
DEST="$HOME/Applications"
mkdir -p "$DEST"
rm -rf "$DEST/SPR2 Analyzer.app"
cp -R "dist/SPR2 Analyzer.app" "$DEST/"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$DEST/SPR2 Analyzer.app" || true
echo
echo "Installed: $DEST/SPR2 Analyzer.app"
echo "Start it from Launchpad, Spotlight or ~/Applications, or double-click a .spr2 file."
read -n1 -rp "Press a key to close."
