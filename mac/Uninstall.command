#!/bin/bash
# Removes SPR2 Analyzer.app, its Python environments, cache and settings.
# Your .spr2 data files and exports are not touched.
read -rp "Remove SPR2 Analyzer from this Mac? [y/N] " ans
[[ "$ans" =~ ^[Yy] ]] || exit 0
rm -rf "$HOME/Applications/SPR2 Analyzer.app" "/Applications/SPR2 Analyzer.app" 2>/dev/null
rm -rf "$HOME/Library/Application Support/SPR2Analyzer" "$HOME/Library/Caches/SPR2Analyzer"
rm -f "$HOME/Library/Preferences/com.spr2analyzer.SPR2Analyzer.plist"
echo "Removed. You can now delete the SPR2Analyzer folder."
read -n1 -rp "Press a key to close."
