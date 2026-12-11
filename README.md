# SPR2 Analyzer 2.0

Desktop app for BioNavis MP-SPR Navi **.spr2** files. It covers the SPR Navi Data Viewer (Browser, SPR curves, sensorgram parameters, events, advanced export) and adds kinetics, a layer solver and export of every table and graph.

## Install (Windows, no Python needed)
1. Download `SPR2Analyzer-2.0.0-win64.zip` and unzip it anywhere.
2. Double-click **`Install.bat`**. No admin rights are needed.
   * The standalone app (`SPR2 Analyzer\SPR2 Analyzer.exe`) is copied to `%LOCALAPPDATA%\Programs\SPR2Analyzer`.
   * Start menu and desktop shortcuts are added, `.spr2` files open in the app when double-clicked, and the app is listed under Settings ▸ Apps.
3. Start **SPR2 Analyzer** from the Start menu, or double-click a `.spr2` file.

You can also run `SPR2 Analyzer\SPR2 Analyzer.exe` straight from the unzipped folder without installing. `Uninstall.bat` (also in the program folder and in Settings ▸ Apps) removes the app, shortcuts, file link, cache and search index. Your `.spr2` data, saved analyses and exports are not touched.

**From source (developers, macOS, or no zip):** double-click `windows\SPR2Analyzer.bat` (or `SPR2Analyzer.bat`). The first run sets up a Python environment in `%LOCALAPPDATA%\SPR2Analyzer\venv` (Python 3.9–3.13, about 150 MB download). `Install.bat` from a source checkout installs this Python version when no built exe is present. On macOS see `mac/`.

**Build the exe:** `windows\build.bat` (add `--test` to run the tests first). It creates a separate build environment in `.buildenv`, then writes `dist\SPR2 Analyzer\SPR2 Analyzer.exe` and `dist\SPR2Analyzer-<version>-win64.zip`. Smoke test of a build the way a user runs it: `powershell -ExecutionPolicy Bypass -File windows\smoketest.ps1 <file.spr2>` unzips the release zip to a temporary folder and runs `"SPR2 Analyzer.exe" --selftest <file> <folder>` with a clean PATH (no Python or conda), so a missing DLL shows up; it prints `selftest.log` and returns the exe's exit code (0 = pass).

Opening a large file (270 MB) the first time takes about 15 s; after that it loads from a cache in about 0.1 s. File ▸ Reload ignores the cache.

## Pages
| Page | What it does |
|---|---|
| **Browser** | The start page. Lists every `.spr2` in the data folder (default `C:\SPR-Navi\Measured Data`, otherwise the last folder used) and its subfolders. Search by file name, user, liquid, measurement type, test plan, instrument serial, date, sample, comment/event text or any field, with **Match all** / **Match any**. Hover a row for all its parameters. The preview shows the init scan, the sensorgram of fixed-angle files and the events table. **Browse files…** opens any file; double-click or **Open** loads the selected one. Indexing reads only the header and events (about 0.05 s per file) and is kept in `%LOCALAPPDATA%\SPR2Analyzer\search_index.json`, updated incrementally. Double-click the logo to see the version. |
| **SPR Curves** | Scan list with time and Min X per channel. **Select calibration**: use the calibration of another `.spr2` file (or a text table) instead of the file's own; everything is recomputed. Multi-select scans, compare slider, history, first/init scan. Markers for peak min, TIR, steepest fall and centroid. Angle or stepper axis. Reflectance, raw values, calibration spectrum or derivative. Export to Winspall `.dto`, CSV/XLSX, image or clipboard. |
| **Sensorgram** | All MP-SPR parameters over time: PeakMinAngle/Intensity, TirAngle/Intensity, Peak−TIR, PureKinetics (with gain G), PeakAmplitude, PW_0.25 (intensity and height), SteepestFall angle/intensity, Centroid, WeightedCentroid, FixedAngleIntensity. Double graph, reference channel and gain, per-channel offsets and auto-offset, t=0 at cursor, smoothing, spike removal. Scaling: normalised, custom, ng/cm² or mdeg. Event lines, a statistics region (mean, Δ, slope, noise) and CSV/XLSX export. |
| **Advanced Export** | Base s. / Inj s. / Inj e. / Tail cursors with a lock option. Can auto-cut every injection event. Baseline correction: slope, level or both. Exports Scrubber2 text and TraceDrawer text. Step tables can be saved and loaded. |
| **Kinetics** | Multi-cycle: global 1:1 Langmuir fit (ka, kd, KD, Rmax, bulk term) and steady-state affinity. Kinetic titration (single-cycle): fit of one or several channels (averaged, mean ± SD) with a choice of model: 1:1, 1:1 + mass transport, cooperative (Hill), heterogeneous ligand, or one-phase association per injection (kobs plot). Each injection's fit starts at the measured response. Colour-coded injections, and a concentration vs Req isotherm with Langmuir fits. Exports to Excel (Summary, Isotherm and Sensorgram sheets) or CSV, and each injection as its own curve (Excel, CSV, TraceDrawer, Scrubber2). |
| **Layer Solver** | Fresnel multilayer fit of any scan for thickness, n and k. Includes presets, a materials list, and a "fit over time" mode. |
| **Temperature & Flow** | Actual and set temperatures for laser, flow cell and prism. Pump speed and other scan metadata. |
| **Settings** | Algorithm parameters and the angle-conversion constants. **Cache and search index:** Clear cache, Populate cache (reads every file of the Browser folder in the background, with progress and Cancel), Rebuild search index. |

Fixed-angle files (measurements without angular scans) open on the Sensorgram page with FixedAngleIntensity; the Operations (parameter) lists are hidden because there are no curves to compute them from, while reference, offsets (Ch offset), smoothing, events and all exports work.

## Export everywhere
* **File ▸ Export ▸ Export all…** (Ctrl+E, toolbar **Export…**) writes one Excel workbook with the sheets *Info*, *Events*, *Sensorgram* (every parameter and channel with the current reference, offsets, smoothing and scaling), *SPR curves* (selected scans), *Kinetics* (results, curves and fits), *Layer fit* and *Temperature & Flow*. Optionally the same sheets as CSV files in a folder.
* **Right-click any table or graph:** Copy (tab-separated, pastes into Excel), Save CSV…, Save XLSX…; graphs also Save image (PNG, SVG, PDF) and Copy image. Ctrl+C copies the selected table cells.
* Every export has column headers with units and a metadata header: file name and path, export time, software version, channel and processing (reference, offsets, smoothing, spike removal, scaling).
* Each page keeps its own export buttons (Winspall `.dto`, Scrubber2 and TraceDrawer text, kinetics workbooks, step tables).

## Menus and shortcuts
File · Edit · View · Tools · Help, plus a toolbar (Open, Save analysis, Export…, Image…, Zoom to extents).
Ctrl+O open, Ctrl+S save analysis, Ctrl+Shift+S save as, Ctrl+E export all, Ctrl+Shift+E image of the page, Ctrl+0 zoom to extents, Ctrl+Shift+D toggle dark, Ctrl+T next theme, F1 handbook ([docs/MANUAL.md](docs/MANUAL.md)), Ctrl+Q exit. On macOS use ⌘ for Ctrl.

## Coverage of the SPR Navi software manual (4.2, chapter 3: Data Viewer)
| Manual feature | SPR2 Analyzer 2.0 |
|---|---|
| Browser: data folder `C:\SPR-Navi\Measured Data` | Browser page, default folder, last folder remembered, subfolders optional |
| Search parameters, Match any / Match all | Ten search fields, Match all / Match any |
| Results table with parameter tooltip | Yes (hover a row) |
| Preview: Init scan, fixed-angle sensorgram, events table | Yes |
| Browse files, double-click / Open | Yes |
| Select calibration | SPR Curves ▸ Calibration ▸ Select calibration (another `.spr2` or a text table) |
| Settings: Clear cache, Populate cache, search index | Settings ▸ Cache and search index (background, cancelable, progress) |
| SPR curves: scan list, compare, history, first / init scan, angle / stepper axis, markers | Yes |
| Sensorgram Operations (PeakMinAngle, PeakMinIntensity, TirAngle, TirIntensity, PeakAngle−TirAngle, PureKinetics, PeakAmplitude, PW_0.25, SteepestFall, Centroid, WeightedCentroid, FixedAngleIntensity) | All present |
| Reference channel, Ch offset, auto offset, t = 0, smoothing, scaling (normalised, custom, ng/cm², mdeg), double graph | Yes |
| Fixed-angle measurements | Operations hidden, Ch offset and reference work (tested on synthetic files) |
| Events: list, codes, notes | Events page, event lane and code editor |
| Advanced Export: cursors, Lock cursors to injection time, double-click injection row moves Base e., Concentration, Edit / Delete, Auto / reset zoom, baseline correction, Import / save step table, Scrubber2 / TraceDrawer | Yes |
| Export of graphs and tables | Everywhere (see above) |
| Instrument control (pump, valves, autosampler) | Not included (needs SPR Navi Control and the instrument) |
| TraceDrawer `.bne` | Replaced by TraceDrawer's text import format |


## Saving an analysis
File ▸ **Save analysis** (Ctrl+S) writes `<measurement>.spra` next to the `.spr2` file. The next time that `.spr2` is opened, the analysis comes back by itself, and the fits are re-run. It holds:
* Sensorgram: parameter, reference, offsets, t = 0, smoothing, scaling, PureKinetics gains, cursor and zoom.
* Advanced Export cursors and cut injections, and the Kinetics curves, injection table, channels and options.
* Settings, the layer model, and notes added in the app.

A `*` in the title bar means there are unsaved changes, and the app asks before closing. **Save analysis as…** saves to another name. **Load analysis…** applies a saved analysis to the open file, for example the same injection scheme on a repeat experiment. Pressing Apply on the Settings page keeps the analysis.

Events dock: click an event to mark it on the sensorgram. Double-click it to compare against the nearest scan.

## Decoded conversions (checked against the Data Viewer's `.bin` cache)
* Reflectance `R = value × 10000 / calibration_counts(pos)`.
* Angle `θ = 60° + asin(sin(k·(pos − TIR_c) + ext₀)/n_prism(λ))`. Here `k = 2.22772e-3 °/step` and `TIR_c` comes from prm_set P1500[26..29]. The wavelengths come from P1500[19..22]. `n_prism` is 1.52012 at 670 nm and 1.51609 at 785 nm.
* Temperature `T = gain·(act − offset)/1e6`.

Agreement with the BioNavis viewer on the test file (5,394 scans): peak angle within 0.005°, TIR within 0.015°, and intensities, widths and centroids within 0.0006.

## Tests
`tests\` holds pytest tests for the exporters, the analysis on a synthetic SPR curve, file reading (full, header-only, calibration, fixed angle, cache), the search index, saved analyses and the main window (offscreen): `.buildenv\Scripts\python.exe -m pytest tests` (set `QT_QPA_PLATFORM=offscreen`).

## Not included
Controlling the instrument: the pump, valves and autosampler need the real hardware and SPR Navi Control. Fixed-angle files are read from the layouts described in the manual (one-point scans, or a fixed-angle data block); this is tested on synthetic files only, because no real fixed-angle file was available. TraceDrawer's proprietary `.bne` format is replaced by a text export that TraceDrawer can import.
