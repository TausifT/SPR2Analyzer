#!/bin/bash
# Builds "dist/SPR2 Analyzer.app" (a standalone app, no Python needed to run it).
#   mac/packaging/build_app.sh          build the app
#   mac/packaging/build_app.sh --dmg    also make dist/SPR2Analyzer-<version>-mac-<arch>.dmg to share
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT="$PWD"
BUILDENV="$HOME/Library/Application Support/SPR2Analyzer/buildenv"
source "$ROOT/mac/packaging/findpy.sh"

if [ ! -x "$BUILDENV/bin/python" ]; then
  find_python || { echo "No Python 3.9-3.13 found. Install Python 3.12 from https://www.python.org/downloads/ (or: brew install python@3.12) and run this again."; exit 1; }
  echo "Creating build environment with $PY"
  "$PY" -m venv "$BUILDENV"
fi
"$BUILDENV/bin/python" -m pip install --upgrade pip >/dev/null
echo "Installing build packages (first time only takes a few minutes)..."
"$BUILDENV/bin/python" -m pip install -q -r "$ROOT/requirements.txt" "pyinstaller>=6.10"
echo "Building SPR2 Analyzer.app (about a minute)..."

"$BUILDENV/bin/python" "$ROOT/mac/packaging/make_icon.py" "$ROOT/mac/packaging/SPR2Analyzer.icns" || echo "(icon skipped)"
"$BUILDENV/bin/pyinstaller" --noconfirm --clean --log-level ERROR \
  --distpath "$ROOT/dist" --workpath "$ROOT/build" "$ROOT/mac/packaging/SPR2Analyzer.spec" \
  2> >(grep -v "conda-meta" >&2)
APP="$ROOT/dist/SPR2 Analyzer.app"
codesign --force --deep --sign - "$APP" 2>/dev/null || true
echo "Built: $APP"

if [ "${1:-}" = "--dmg" ]; then
  VER=$("$BUILDENV/bin/python" -c "import sys; sys.path.insert(0, '$ROOT'); import spr2analyzer; print(spr2analyzer.__version__)")
  DMG="$ROOT/dist/SPR2Analyzer-$VER-mac-$(uname -m).dmg"
  STAGE=$(mktemp -d)
  cp -R "$APP" "$STAGE/"
  ln -s /Applications "$STAGE/Applications"
  rm -f "$DMG"
  hdiutil create -volname "SPR2 Analyzer" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null
  rm -rf "$STAGE"
  echo "Disk image: $DMG"
fi
