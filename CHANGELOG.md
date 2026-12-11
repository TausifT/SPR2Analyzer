# Changelog

## 2.0.0 — Overhaul 2.0

### Install and start
* Standalone Windows app: `SPR2 Analyzer.exe` (PyInstaller, no Python needed), built with `windows\build.bat` into `dist\SPR2 Analyzer\` and `dist\SPR2Analyzer-2.0.0-win64.zip`.
* `Install.bat` installs the exe per user to `%LOCALAPPDATA%\Programs\SPR2Analyzer`, with Start menu and desktop shortcuts, the `.spr2` file link and a Settings ▸ Apps entry. It falls back to the Python version when no exe is present. `Uninstall.bat` removes both kinds of install.
* `.spr2` files passed on the command line (double-click in Explorer) open directly. Hidden `--selftest <file> <folder>` and `--version` flags for build checks.
* Help ▸ About shows the version; double-click the Browser logo for the version too. New app icon.

### New: Browser page (SPR Navi manual 3.x)
* Lists the measurements of a data folder (default `C:\SPR-Navi\Measured Data`, otherwise the last folder used), with ten search fields and Match all / Match any, tooltips with all parameters, and a preview (init scan, fixed-angle sensorgram, events).
* Fast header-only indexing (about 0.05 s per file), cached in `%LOCALAPPDATA%\SPR2Analyzer\search_index.json` and updated incrementally.
* Browse files…, double-click or Open to load a file.

### Manual coverage
* Select calibration: use the calibration of another measurement or a text table.
* Settings ▸ Cache and search index: Clear cache, Populate cache (background, progress, Cancel), Rebuild search index.
* Fixed-angle measurements: read and shown as FixedAngleIntensity; Operations hidden, reference and Ch offset work.
* Advanced Export: "Lock cursors to injection time", Edit / Delete of collected injections, double-click an injection row moves Base e., Import step table.

### Export everywhere
* File ▸ Export ▸ Export all… (Ctrl+E): one Excel workbook (Info, Events, Sensorgram, SPR curves, Kinetics, Layer fit, Temperature & Flow) plus optional CSV folder.
* Right-click on every table and graph: Copy, Save CSV, Save XLSX; graphs also Save image (PNG / SVG / PDF) and Copy image.
* Headers with units and a metadata header (file, export time, software version, channel, processing) in every export.

### Look and feel
* New design system (Daylight / Midnight and four more themes), colour-blind-safe channel palette, File · Edit · View · Tools · Help menus, toolbar, Toggle dark (Ctrl+Shift+D), Zoom to extents (Ctrl+0), Handbook (F1).
* Empty graphs show a hint; kinetics injections use a sequential colour ramp in concentration order; fit status shown in colour.

### Quality
* pytest suite (`tests\`): exporters, analysis on synthetic SPR curves, file reading, search index, saved analyses, main window offscreen.
* Saved analyses (`.spra`) version 2 also keep the selected calibration; 1.x analyses still load.
